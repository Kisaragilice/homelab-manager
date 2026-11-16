"""Validated backup restore (preview + apply).

There is deliberately no second backup engine: the safety backup is produced by
the existing ``bin/homelab-manager backup`` command.  File application is
staged and atomic per file, and every destination must resolve below
``/home/server``.  A test-only ``root_prefix`` can redirect destinations.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import tarfile
import threading
import time
from datetime import datetime, timezone

from ..config import (
    DISPATCHER,
    PROJECT_ROOT,
    RESTORE_DIR,
    STATE_FILE,
    config_value,
    get_settings,
)
from . import audit, backups, commands, runner

SERVER_ROOT = pathlib.Path("/home/server")
PREVIEW_TTL = 600.0
MAX_PREVIEWS = 20
_KNOWN_TOP = {"compose", "env", "dockge", "sources.tar", "crafty.tar", "databases", "MANIFEST.json"}

_lock = threading.Lock()
_previews: dict[str, dict] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fresh_state() -> dict:
    try:
        with STATE_FILE.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _compose_map(manifest: dict) -> dict[str, pathlib.Path]:
    mapping: dict[str, pathlib.Path] = {}
    for item in manifest.get("compose_files") or []:
        path = pathlib.Path(str(item))
        if not path.is_absolute():
            raise ValueError(f"compose_files memuat path non-absolut: {item}")
        name = path.parent.name
        if name in mapping and mapping[name] != path:
            raise ValueError(f"nama project compose ganda di manifest: {name}")
        mapping[name] = path
    return mapping


def _destination_for(member: str, compose_map: dict[str, pathlib.Path]) -> pathlib.Path | None:
    """Map an archive member to its absolute destination (or ``None``)."""
    if member == "MANIFEST.json":
        return None
    if member in ("sources.tar", "crafty.tar") or member.startswith("databases/"):
        return None

    if member.startswith("compose/"):
        parts = member.split("/")
        if len(parts) < 3:
            raise ValueError(f"struktur compose tidak valid: {member}")
        parent = parts[1]
        target = compose_map.get(parent)
        if target is None:
            raise ValueError(f"compose '{parent}' tidak ada di MANIFEST.json — restore dibatalkan")
        return target

    if member.startswith("env/"):
        relative = member[len("env/") :]
        if relative.startswith("home/server/"):
            relative = relative[len("home/server/") :]
        if not relative or relative.startswith("/"):
            raise ValueError(f"env tidak valid: {member}")
        return SERVER_ROOT / relative

    if member.startswith("dockge/"):
        name = member[len("dockge/") :]
        if not name or "/" in name:
            raise ValueError(f"entri dockge tidak valid: {member}")
        if name == "dockge.db":
            relative = "home/server/dockge/data/dockge.db"
        else:
            relative = f"home/server/dockge/{name}"
        return pathlib.Path("/") / relative

    raise ValueError(f"komponen arsip tidak dikenal: {member}")


def _component_summary(summary: dict, manifest: dict) -> list[dict]:
    files = summary.get("file_list") or []
    components: list[dict] = []
    compose = [item for item in files if item.startswith("compose/")]
    env = [item for item in files if item.startswith("env/")]
    dockge = [item for item in files if item.startswith("dockge/")]
    if compose:
        components.append(
            {
                "key": "compose",
                "label": "Compose files",
                "count": len(compose),
                "targets": manifest.get("compose_files") or [],
                "note": "Menimpa docker-compose.yml project aktif.",
            }
        )
    if env:
        env_targets = []
        for item in env:
            relative = item[len("env/") :]
            if relative.startswith("home/server/"):
                relative = relative[len("home/server/") :]
            env_targets.append("/home/server/" + relative)
        components.append(
            {
                "key": "env",
                "label": "Environment files",
                "count": len(env),
                "targets": env_targets,
                "note": "Berisi .env (secret). Isi file tidak pernah ditampilkan di dashboard.",
            }
        )
    if dockge:
        components.append(
            {
                "key": "dockge",
                "label": "Dockge config & database",
                "count": len(dockge),
                "targets": ["/home/server/dockge/" + item[len("dockge/") :] for item in dockge],
                "note": "Database Dockge akan ditimpa; konfigurasi Dockge tidak diubah oleh dashboard.",
            }
        )
    if "sources.tar" in (summary.get("top_level") or []):
        components.append(
            {
                "key": "sources",
                "label": "Sumber project (sources.tar)",
                "count": None,
                "targets": [],
                "note": "Mengekstrak kode project di bawah /home/server.",
            }
        )
    if "crafty.tar" in (summary.get("top_level") or []):
        components.append(
            {
                "key": "crafty",
                "label": "Crafty config",
                "count": None,
                "targets": [],
                "note": "Mengekstrak konfigurasi Crafty di bawah /home/server/homelab/crafty.",
            }
        )
    dbs = (manifest.get("databases") or {})
    if isinstance(dbs, dict) and dbs:
        components.append(
            {
                "key": "databases",
                "label": "Database dump",
                "count": len(dbs),
                "targets": [],
                "note": "Restore database bersifat opsional dan harus dicentang terpisah.",
                "databases": {
                    name: {
                        "ok": bool(info.get("ok")) if isinstance(info, dict) else False,
                        "file": pathlib.Path(str(info.get("file") or "")).name if isinstance(info, dict) else None,
                    }
                    for name, info in dbs.items()
                    if isinstance(info, dict)
                },
            }
        )
    return components


def _preview_targets(summary: dict, manifest: dict) -> list[pathlib.Path]:
    try:
        compose_map = _compose_map(manifest)
    except ValueError:
        compose_map = {}
    targets: list[pathlib.Path] = []
    for member in summary.get("file_list") or []:
        try:
            dest = _destination_for(member, compose_map)
        except ValueError:
            continue
        if dest is not None:
            targets.append(dest)
    return targets


def preview(kind: str, name: str) -> dict:
    path = backups.resolve_archive(kind, name)
    stat = path.stat()
    verification = backups._verify(path)
    summary = backups.inspect_archive(path)
    manifest = backups.manifest_for(path) or {}
    top = set(summary.get("top_level") or [])
    unknown = top - _KNOWN_TOP
    if unknown:
        raise ValueError("arsip memuat komponen di luar cakupan restore: " + ", ".join(sorted(unknown)))

    compose_map = _compose_map(manifest)
    for member in summary.get("file_list") or []:
        _destination_for(member, compose_map)  # validates all known members

    targets = _preview_targets(summary, manifest)
    existing = [str(item) for item in targets if item.exists()]
    nested = bool({"sources.tar", "crafty.tar"} & top)
    overwrite_risk = bool(existing) or nested

    settings = get_settings()
    token = secrets.token_urlsafe(24)
    entry = {
        "token": token,
        "kind": kind,
        "name": name,
        "path": str(path),
        "mtime_ns": stat.st_mtime_ns,
        "size": stat.st_size,
        "created": time.time(),
        "summary": summary,
        "manifest": manifest,
        "targets": [str(item) for item in targets],
        "existing": existing,
        "overwrite_risk": overwrite_risk,
    }
    with _lock:
        now = time.time()
        for key, item in list(_previews.items()):
            if now - item["created"] > PREVIEW_TTL:
                _previews.pop(key, None)
        while len(_previews) >= MAX_PREVIEWS:
            _previews.pop(next(iter(_previews)))
        _previews[token] = entry

    warnings = [
        "Restore menimpa file aktif. Backup pengaman dibuat terlebih dahulu memakai engine backup yang ada.",
        "Jangan menutup dashboard saat restore berjalan.",
    ]
    if existing:
        warnings.append(f"{len(existing)} file tujuan sudah ada dan akan ditimpa.")
    if nested:
        warnings.append("Arsip berisi sources.tar/crafty.tar; banyak file project akan ditimpa.")
    if "databases" in top:
        warnings.append("Restore database hanya berjalan bila Anda mencentang opsi database.")

    return {
        "token": token,
        "kind": kind,
        "name": name,
        "size": stat.st_size,
        "size_human": backups._human_size(stat.st_size),
        "verified": verification.get("status"),
        "archive": summary,
        "manifest": manifest and backups._public_manifest(manifest),
        "components": _component_summary(summary, manifest),
        "existing_targets": existing[:100],
        "existing_count": len(existing),
        "overwrite_risk": overwrite_risk,
        "requires_overwrite_ack": bool(existing) or nested,
        "databases_available": bool((manifest.get("databases") or {})),
        "root_prefix": str(settings.restore_root_prefix or "/"),
        "warnings": warnings,
        "expires_in": int(PREVIEW_TTL),
    }


def _drop_preview(token: str) -> dict:
    with _lock:
        entry = _previews.pop(token or "", None)
    if not entry:
        raise ValueError("preview restore tidak ditemukan atau sudah kedaluwarsa")
    if time.time() - entry["created"] > PREVIEW_TTL:
        raise ValueError("preview restore sudah kedaluwarsa")
    return entry


def start(token: str, confirm: bool, restore_databases: bool, acknowledge_overwrite: bool) -> tuple[dict | None, int, str | None]:
    if not confirm:
        return None, 400, "restore memerlukan konfirmasi eksplisit"
    entry = _drop_preview(token)
    if entry["overwrite_risk"] and not acknowledge_overwrite:
        return None, 400, "restore berpotensi menimpa data aktif — konfirmasi penimpaan diperlukan"

    path = pathlib.Path(entry["path"])
    try:
        stat = path.stat()
    except OSError:
        return None, 404, "arsip backup tidak lagi tersedia"
    if stat.st_mtime_ns != entry["mtime_ns"] or stat.st_size != entry["size"]:
        return None, 409, "arsip berubah setelah preview — ulangi preview"

    job, status, error = runner.start_custom(
        "restore",
        f"Restore {entry['name']}",
        f"restore {entry['kind']}/{entry['name']}",
        lambda job, emit, timeout: _run(job, emit, timeout, entry, restore_databases),
        get_settings().command_timeout_backup,
    )
    if error:
        return None, status, error
    return job, status, None


def _run(job: dict, emit, timeout: int, entry: dict, restore_databases: bool) -> tuple[bool, str | None]:
    settings = get_settings()
    prefix = settings.restore_root_prefix.resolve()
    job_id = job["id"]
    workdir = RESTORE_DIR / job_id
    extract_dir = workdir / "extract"
    report_path = workdir / "report.json"
    applied: list[str] = []
    databases: dict = {}

    def write_report(payload: dict) -> None:
        try:
            workdir.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            report_path.chmod(0o600)
        except OSError:
            pass

    try:
        extract_dir.mkdir(parents=True, exist_ok=False, mode=0o700)
    except OSError as exc:
        return False, f"tidak dapat menyiapkan direktori restore: {exc}"

    try:
        emit(f"Arsip   : {entry['kind']}/{entry['name']}")
        emit(f"Tujuan  : {prefix}")
        emit("Langkah 1/5 — verifikasi integritas arsip")
        verification = backups._verify(pathlib.Path(entry["path"]))
        if verification.get("status") not in ("verified", "missing_sidecar", "invalid_sidecar"):
            raise RuntimeError(
                "SHA256 arsip tidak cocok — restore dibatalkan (file mungkin rusak/diubah)"
            )
        summary = backups.inspect_archive(pathlib.Path(entry["path"]))
        emit(f"Arsip valid: {summary['entries']} entri, {summary['uncompressed_human']} tidak terkompresi")

        emit("Langkah 2/5 — backup pengaman kondisi saat ini")
        before = _fresh_state().get("backup") or {}
        safety_archive, safety_error = _safety_backup(emit, timeout)
        if safety_error:
            raise RuntimeError(safety_error)
        emit(f"Backup pengaman: {pathlib.Path(str(safety_archive or '')).name or 'tidak diketahui'}")

        emit("Langkah 3/5 — ekstraksi ke area staging")
        _extract_archive(pathlib.Path(entry["path"]), extract_dir, emit)
        manifest = backups.manifest_for(pathlib.Path(entry["path"])) or entry["manifest"]
        compose_map = _compose_map(manifest)

        emit("Langkah 4/5 — menyiapkan daftar file tujuan")
        ops = _build_operations(extract_dir, compose_map, prefix, emit)
        for src, dest in ops:
            _assert_safe_destination(dest, prefix, job_id)

        emit("Langkah 5/5 — menerapkan file secara atomik")
        applied = _apply_operations(ops, prefix, job_id, emit)

        if restore_databases:
            emit("Restore database diminta — menjalankan dump database")
            databases = _restore_databases(extract_dir, manifest, emit, timeout)
            failed = [name for name, item in databases.items() if not item.get("ok")]
            if failed:
                raise RuntimeError("restore database gagal: " + ", ".join(failed))
        else:
            emit("Database tidak direstore (opsi tidak dipilih).")

        payload = {
            "ok": True,
            "kind": entry["kind"],
            "name": entry["name"],
            "started_from": job["started_at"],
            "finished_at": _now_iso(),
            "safety_backup": safety_archive,
            "previous_backup_state": {
                "archive": before.get("archive"),
                "finished_at": before.get("finished_at"),
            },
            "applied_files": len(applied),
            "applied": applied[:500],
            "applied_truncated": len(applied) > 500,
            "databases": databases,
            "root_prefix": str(prefix),
        }
        write_report(payload)
        audit.record(
            "backup-restore",
            kind=entry["kind"],
            name=entry["name"],
            applied=len(applied),
            safety_backup=pathlib.Path(str(safety_archive or "")).name,
            databases=list(databases),
            ok=True,
        )
        emit(f"Selesai: {len(applied)} file dipulihkan. Backup pengaman tersedia.")
        return True, None
    except Exception as exc:  # noqa: BLE001 - report every failure explicitly
        message = f"{type(exc).__name__}: {exc}"
        payload = {
            "ok": False,
            "kind": entry["kind"],
            "name": entry["name"],
            "finished_at": _now_iso(),
            "error": message,
            "applied_files": len(applied),
            "applied": applied[:500],
            "databases": databases,
            "root_prefix": str(prefix),
            "note": "Restore TIDAK diklaim berhasil. Gunakan backup pengaman bila perlu rollback.",
        }
        write_report(payload)
        audit.record(
            "backup-restore",
            kind=entry["kind"],
            name=entry["name"],
            applied=len(applied),
            error=message[:300],
            ok=False,
        )
        emit(f"GAGAL: {message}")
        if applied:
            emit(f"File yang sudah diterapkan: {len(applied)} (lihat report.json).")
        return False, message
    finally:
        shutil.rmtree(extract_dir, ignore_errors=True)


def _safety_backup(emit, timeout: int) -> tuple[str | None, str | None]:
    emit("$ homelab-manager backup")
    try:
        proc = subprocess.Popen(
            [str(DISPATCHER), "backup"],
            cwd=str(PROJECT_ROOT),
            env=commands.base_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
    except OSError as exc:
        return None, f"backup pengaman tidak dapat dijalankan: {exc}"

    assert proc.stdout is not None
    for line in proc.stdout:
        emit(line.rstrip("\n"))
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        return None, "backup pengaman melewati batas waktu — restore dibatalkan"
    if code != 0:
        return None, f"backup pengaman gagal (exit {code}) — restore dibatalkan"
    archive = (_fresh_state().get("backup") or {}).get("archive")
    if not archive:
        return None, "backup pengaman tidak menghasilkan arsip — restore dibatalkan"
    return str(archive), None


def _extract_archive(path: pathlib.Path, staging: pathlib.Path, emit) -> None:
    from compression import zstd

    count = 0
    try:
        with zstd.ZstdFile(path, "rb") as compressed:
            with tarfile.open(fileobj=compressed, mode="r|") as archive:
                for member in archive:
                    normalized = backups._normalize_member(member.name)
                    if not normalized:
                        continue
                    if member.isdir():
                        continue
                    if not member.isfile():
                        raise RuntimeError(f"tipe entri tidak diizinkan: {member.name}")
                    dest = staging / normalized
                    try:
                        dest.relative_to(staging)
                    except ValueError as exc:
                        raise RuntimeError("entri arsip keluar dari staging") from exc
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    handle = archive.extractfile(member)
                    if handle is None:
                        raise RuntimeError(f"tidak dapat membaca entri: {member.name}")
                    with dest.open("wb") as out, handle:
                        shutil.copyfileobj(handle, out, 1024 * 1024)
                    try:
                        os.chmod(dest, member.mode & 0o777)
                    except OSError:
                        pass
                    count += 1
    except (ValueError, RuntimeError):
        raise
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"ekstraksi arsip gagal: {type(exc).__name__}") from exc
    if count == 0:
        raise RuntimeError("arsip tidak memuat file untuk direstore")
    emit(f"Ekstraksi selesai: {count} file di staging")


def _build_operations(
    staging: pathlib.Path,
    compose_map: dict[str, pathlib.Path],
    prefix: pathlib.Path,
    emit,
) -> list[tuple[pathlib.Path, pathlib.Path]]:
    ops: list[tuple[pathlib.Path, pathlib.Path]] = []
    for path in sorted(staging.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(staging).as_posix()

        if relative in ("sources.tar", "crafty.tar"):
            ops.extend(_nested_operations(path, prefix, relative, emit))
            continue
        if relative.startswith("databases/"):
            continue

        dest = _destination_for(relative, compose_map)
        if dest is None:
            continue
        # Redirect through the test/configurable prefix while keeping the
        # /home/server component from the absolute destination.
        try:
            tail = dest.relative_to(SERVER_ROOT)
            real_dest = prefix / "home" / "server" / tail
        except ValueError as exc:
            raise RuntimeError(f"tujuan restore di luar /home/server: {dest}") from exc
        ops.append((path, real_dest))
    if not ops:
        raise RuntimeError("tidak ada file yang dapat direstore dari arsip ini")
    return ops


def _nested_operations(
    tar_path: pathlib.Path, prefix: pathlib.Path, label: str, emit
) -> list[tuple[pathlib.Path, pathlib.Path]]:
    staging = tar_path.parent / f".nested-{tar_path.stem}"
    staging.mkdir(parents=True, exist_ok=True)
    ops: list[tuple[pathlib.Path, pathlib.Path]] = []
    try:
        with tarfile.open(tar_path, "r:") as archive:
            for member in archive:
                normalized = backups._normalize_member(member.name)
                if not normalized or member.isdir():
                    continue
                if not member.isfile():
                    raise RuntimeError(f"{label}: tipe entri tidak diizinkan ({member.name})")
                if not normalized.startswith("home/server/"):
                    raise RuntimeError(f"{label}: entri di luar /home/server ({member.name})")
                dest = prefix / normalized
                out = staging / normalized
                out.parent.mkdir(parents=True, exist_ok=True)
                handle = archive.extractfile(member)
                if handle is None:
                    raise RuntimeError(f"{label}: entri tidak dapat dibaca")
                with out.open("wb") as fh, handle:
                    shutil.copyfileobj(handle, fh, 1024 * 1024)
                try:
                    os.chmod(out, member.mode & 0o777)
                except OSError:
                    pass
                ops.append((out, dest))
    except (ValueError, RuntimeError):
        raise
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"{label}: ekstraksi gagal: {type(exc).__name__}") from exc
    emit(f"{label}: {len(ops)} file disiapkan")
    return ops


def _assert_safe_destination(dest: pathlib.Path, prefix: pathlib.Path, job_id: str) -> None:
    try:
        resolved_prefix = prefix.resolve()
    except OSError as exc:
        raise RuntimeError(f"root restore tidak valid: {exc}") from exc
    try:
        dest.relative_to(resolved_prefix)
    except ValueError as exc:
        raise RuntimeError(f"tujuan keluar dari root restore: {dest}") from exc
    if dest.is_symlink():
        raise RuntimeError(f"tujuan adalah symlink — ditolak: {dest}")
    if dest.exists() and dest.is_dir():
        raise RuntimeError(f"tujuan adalah direktori: {dest}")
    parent = dest.parent
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    try:
        parent.resolve().relative_to(resolved_prefix)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"parent tujuan keluar dari root restore: {dest.parent}") from exc


def _apply_operations(
    ops: list[tuple[pathlib.Path, pathlib.Path]],
    prefix: pathlib.Path,
    job_id: str,
    emit,
) -> list[str]:
    applied: list[str] = []
    for src, dest in ops:
        _assert_safe_destination(dest, prefix, job_id)
        tmp = dest.parent / f".hm-restore-{job_id}.tmp"
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with src.open("rb") as reader, tmp.open("wb") as writer:
                shutil.copyfileobj(reader, writer, 1024 * 1024)
                writer.flush()
                os.fsync(writer.fileno())
            try:
                os.chmod(tmp, src.stat().st_mode & 0o777)
            except OSError:
                pass
            _assert_safe_destination(dest, prefix, job_id)
            os.replace(tmp, dest)
            applied.append(str(dest))
        except Exception as exc:  # noqa: BLE001
            try:
                tmp.unlink()
            except OSError:
                pass
            raise RuntimeError(
                f"gagal menerapkan {dest}: {type(exc).__name__}: {exc}"
            ) from exc
    emit(f"File diterapkan: {len(applied)}")
    return applied


def _container_running(name: str) -> bool:
    result = commands.run(["docker", "inspect", "-f", "{{.State.Running}}", name], timeout=15)
    return result["ok"] and result["stdout"].strip() == "true"


def _container_env_keys(name: str) -> dict[str, str]:
    result = commands.run(
        ["docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", name],
        timeout=15,
    )
    keys: dict[str, str] = {}
    if result["ok"]:
        for line in result["stdout"].splitlines():
            key, _, value = line.partition("=")
            keys[key] = value
    return keys


def _restore_databases(
    staging: pathlib.Path, manifest: dict, emit, timeout: int
) -> dict:
    results: dict[str, dict] = {}
    db_dir = staging / "databases"
    declared = manifest.get("databases") or {}

    pg_file = db_dir / f"postgres-{config_value('backup', 'pg_db', 'lrcmis')}.dump"
    if any(db_dir.glob("postgres-*.dump")):
        files = sorted(db_dir.glob("postgres-*.dump"))
        pg_file = files[0]
    if pg_file.is_file():
        container = config_value("backup", "pg_container", "lrcmis-db")
        user = config_value("backup", "pg_user", "lrcmis")
        database = config_value("backup", "pg_db", "lrcmis")
        results["postgresql"] = _pg_restore(pg_file, container, user, database, emit, timeout)
    elif isinstance(declared.get("postgresql"), dict) and declared["postgresql"].get("ok"):
        results["postgresql"] = {"ok": False, "error": "dump postgresql tidak ditemukan di arsip"}

    maria_file = db_dir / "mariadb-all.sql"
    if maria_file.is_file():
        container = config_value("backup", "mariadb_container", "stokbarang-db-1")
        results["mariadb"] = _maria_restore(maria_file, container, emit, timeout)
    elif isinstance(declared.get("mariadb"), dict) and declared["mariadb"].get("ok"):
        results["mariadb"] = {"ok": False, "error": "dump mariadb tidak ditemukan di arsip"}

    if not results:
        results["database"] = {"ok": False, "error": "tidak ada dump database di arsip"}
    return results


def _pg_restore(path, container, user, database, emit, timeout) -> dict:
    if not _container_running(container):
        return {"ok": False, "error": f"container {container} tidak berjalan"}
    emit(f"postgresql: pg_restore ke {container}/{database}")
    try:
        with path.open("rb") as handle:
            proc = subprocess.run(
                ["docker", "exec", "-i", container, "pg_restore", "-U", user, "-d", database, "--clean", "--if-exists"],
                stdin=handle,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=timeout,
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": f"pg_restore gagal: {type(exc).__name__}"}
    output = (proc.stdout or b"").decode("utf-8", "replace").strip().splitlines()
    if proc.returncode != 0:
        return {"ok": False, "error": (output[-1] if output else f"exit {proc.returncode}")[:300]}
    return {"ok": True, "lines": len(output)}


def _maria_restore(path, container, emit, timeout) -> dict:
    if not _container_running(container):
        return {"ok": False, "error": f"container {container} tidak berjalan"}
    keys = _container_env_keys(container)
    pass_var = next(
        (key for key in ("MARIADB_ROOT_PASSWORD", "MYSQL_ROOT_PASSWORD") if keys.get(key)),
        None,
    )
    if not pass_var:
        return {"ok": False, "error": "variabel password root MariaDB tidak ditemukan"}
    emit(f"mariadb: restore ke {container}")
    inner = f'MYSQL_PWD="${{{pass_var}}}" exec mariadb -uroot'
    try:
        with path.open("rb") as handle:
            proc = subprocess.run(
                ["docker", "exec", "-i", container, "sh", "-c", inner],
                stdin=handle,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=timeout,
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": f"mariadb restore gagal: {type(exc).__name__}"}
    output = (proc.stdout or b"").decode("utf-8", "replace").strip().splitlines()
    if proc.returncode != 0:
        return {"ok": False, "error": (output[-1] if output else f"exit {proc.returncode}")[:300]}
    return {"ok": True, "lines": len(output)}
