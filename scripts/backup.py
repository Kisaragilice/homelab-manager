#!/usr/bin/env python3
"""Backup terpadu homelab — compose, konfigurasi, kode, dan dump database.

Aturan:
  * Tidak menghentikan / me-restart container. Dump DB memakai pg_dump dan
    mariadb-dump di dalam container yang sudah berjalan (konsisten, tanpa stop).
  * Tidak menyalin node_modules, cache, build artifact, atau log.
  * Backup ditulis HANYA di /home/server/homelab-manager/backups.
  * Arsip mengandung secret (.env) sehingga dibuat mode 600 dan direktori 700.
  * Backup lokal tidak melindungi dari kegagalan disk; hal ini selalu
    dilaporkan di state, laporan, dan notifikasi.

Gunakan `--dry-run` untuk melihat rencana tanpa menulis apa pun.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import common  # noqa: E402

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

COMPOSE_FILES = [
    "/home/server/dockge/docker-compose.yml",
    "/home/server/homelab/cloudflared/docker-compose.yml",
    "/home/server/homelab/crafty/docker-compose.yml",
    "/home/server/homelab/LRCMIS-Laundry-Project/docker-compose.yml",
    "/home/server/homelab/playitgg/docker-compose.yml",
    "/home/server/homelab/portofolio/docker-compose.yml",
    "/home/server/homelab/tailscale/docker-compose.yml",
    "/home/server/gubay/cloudflared-gubay/docker-compose.yml",
    "/home/server/gubay/stokbarang-revisi/docker-compose.yml",
]

PROJECT_DIRS = [
    "/home/server/homelab/cloudflared",
    "/home/server/homelab/playitgg",
    "/home/server/homelab/portofolio",
    "/home/server/homelab/tailscale",
    "/home/server/homelab/LRCMIS-Laundry-Project",
    "/home/server/gubay/cloudflared-gubay",
    "/home/server/gubay/stokbarang-revisi",
]

EXCLUDES = [
    ".env",
    "node_modules",
    ".cache",
    ".next",
    "dist",
    "build",
    "coverage",
    ".venv",
    "__pycache__",
    "*.log",
    "*.tmp",
]


def env_files() -> list[str]:
    found = []
    for root in PROJECT_DIRS:
        base = Path(root)
        if not base.is_dir():
            continue
        for pattern in (".env", ".env.*", "client/.env", "client/.env.*", "server/.env", "server/.env.*"):
            for path in base.glob(pattern):
                if path.is_file() and "node_modules" not in str(path):
                    found.append(str(path))
    return sorted(set(found))


def free_gb(path: str) -> float:
    return common.disk_free_bytes(path) / 1024**3


def sqlite_backup(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    try:
        out = sqlite3.connect(dst)
        try:
            con.backup(out)
        finally:
            out.close()
    finally:
        con.close()


def container_running(name: str) -> bool:
    try:
        proc = common.run(["docker", "inspect", "-f", "{{.State.Running}}", name], timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def container_env_keys(name: str) -> dict[str, str]:
    """Ambil KEY=value dari container; hanya dipakai untuk nama variabel."""
    try:
        proc = common.run(["docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", name], timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    keys = {}
    for line in proc.stdout.splitlines():
        key, _, val = line.partition("=")
        keys[key] = val
    return keys


def dump_postgres(cfg, staging: Path) -> dict:
    container = cfg.get("backup", "pg_container", fallback="lrcmis-db")
    user = cfg.get("backup", "pg_user", fallback="lrcmis")
    database = cfg.get("backup", "pg_db", fallback="lrcmis")
    target = staging / "databases" / f"postgres-{database}.dump"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not container_running(container):
        return {"ok": False, "error": f"container {container} tidak berjalan (tidak dijalankan paksa)"}
    cmd = ["docker", "exec", container, "pg_dump", "-U", user, "-d", database, "-Fc"]
    try:
        with open(target, "wb") as fh:
            proc = subprocess.run(cmd, stdout=fh, stderr=subprocess.PIPE, timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": f"pg_dump gagal: {type(exc).__name__}"}
    if proc.returncode != 0:
        return {"ok": False, "error": "pg_dump gagal: " + proc.stderr.decode("utf-8", "replace")[:200]}
    return {"ok": True, "file": str(target.relative_to(staging)), "bytes": target.stat().st_size}


def dump_mariadb(cfg, staging: Path) -> dict:
    container = cfg.get("backup", "mariadb_container", fallback="stokbarang-db-1")
    target = staging / "databases" / "mariadb-all.sql"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not container_running(container):
        return {"ok": False, "error": f"container {container} tidak berjalan (tidak dijalankan paksa)"}

    keys = container_env_keys(container)
    pass_var = next(
        (k for k in ("MARIADB_ROOT_PASSWORD", "MYSQL_ROOT_PASSWORD") if keys.get(k)),
        None,
    )
    if not pass_var:
        return {"ok": False, "error": "variabel password root MariaDB tidak ditemukan"}

    inner = (
        f'MYSQL_PWD="${{{pass_var}}}" exec mariadb-dump -uroot '
        "--single-transaction --quick --routines --events --all-databases"
    )
    cmd = ["docker", "exec", container, "sh", "-c", inner]
    try:
        with open(target, "wb") as fh:
            proc = subprocess.run(cmd, stdout=fh, stderr=subprocess.PIPE, timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": f"mariadb-dump gagal: {type(exc).__name__}"}
    if proc.returncode != 0:
        return {"ok": False, "error": "mariadb-dump gagal: " + proc.stderr.decode("utf-8", "replace")[:200]}
    return {"ok": True, "file": str(target.relative_to(staging)), "bytes": target.stat().st_size}


def tar_paths(target: Path, sources: list[str], excludes: list[str], warnings: list[str]) -> None:
    cmd = ["tar", "-C", "/", "--ignore-failed-read", "-cf", str(target)]
    for pattern in excludes:
        cmd += ["--exclude", pattern]
    cmd += [src.lstrip("/") for src in sources]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if proc.returncode != 0:
        warnings.append((proc.stderr or "tar gagal").strip().splitlines()[-1][:200])


def collect_images_manifest() -> list[dict]:
    rows = common.docker_containers()
    images = sorted({(r.get("Image") or "").strip() for r in rows if r.get("Image")})
    out = []
    for image in images:
        digests = common.docker_image_digests(image)
        try:
            proc = common.run(["docker", "image", "inspect", image, "-f", "{{.Id}}"], timeout=15)
            image_id = proc.stdout.strip() if proc.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            image_id = None
        out.append({"image": image, "id": image_id, "repo_digests": digests})
    return out


def symlink_map() -> list[dict]:
    base = Path("/home/server/dockge-stacks")
    result = []
    if not base.is_dir():
        return result
    for entry in sorted(base.iterdir()):
        if entry.is_symlink():
            result.append({"name": entry.name, "target": os.readlink(entry)})
    return result


def prune(directory: Path, keep: int, pattern: str = "backup-*.tar.zst") -> list[str]:
    if keep < 0 or not directory.is_dir():
        return []
    files = sorted(directory.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    removed = []
    for old in files[keep:]:
        try:
            sidecar = old.with_suffix(old.suffix + ".sha256")
            old.unlink()
            if sidecar.exists():
                sidecar.unlink()
            removed.append(old.name)
        except OSError:
            pass
    return removed


def build_plan(cfg) -> list[str]:
    plan = ["compose files (9)", "env files", "dockge DB (sqlite online backup)", "sumber project"]
    if cfg.getboolean("backup", "include_crafty_config", fallback=True):
        plan.append("crafty config")
    if cfg.getboolean("backup", "include_crafty_servers", fallback=False):
        plan.append("crafty servers")
    plan.append("dump PostgreSQL + MariaDB")
    if cfg.getboolean("backup", "include_git", fallback=False):
        plan.append(".git")
    if cfg.getboolean("backup", "include_htdocs_volume", fallback=False):
        plan.append("volume htdocs_db_data")
    if cfg.getboolean("backup", "include_tailscale_state", fallback=False):
        plan.append("tailscale-state")
    return plan


def main(argv: list[str]) -> int:
    cfg = common.load_config()
    dry_run = "--dry-run" in argv
    state = common.load_state(cfg)
    root = common.root_path(cfg, cfg.get("backup", "backup_root", fallback="backups"))
    daily = root / "daily"
    weekly = root / "weekly"
    min_free = cfg.getfloat("backup", "min_free_gb", fallback=10)
    keep_daily = cfg.getint("backup", "keep_daily", fallback=7)
    keep_weekly = cfg.getint("backup", "keep_weekly", fallback=4)
    weekly_day = cfg.get("backup", "weekly_day", fallback="sunday").lower()
    stamp = common.now(cfg).strftime("%Y%m%d-%H%M%S")
    name = f"backup-{stamp}.tar.zst"
    target = daily / name
    warnings: list[str] = []

    try:
        with common.FileLock(cfg, "backup"):
            if dry_run:
                print("Rencana backup (dry-run, tidak menulis apa pun):")
                for item in build_plan(cfg):
                    print(f"  - {item}")
                print(f"Tujuan     : {target}")
                print(f"Ruang bebas: {free_gb('/'):.1f} GB (minimum {min_free:.0f} GB)")
                print(f"Retensi    : {keep_daily} harian / {keep_weekly} mingguan")
                print("Env files  :")
                for path in env_files():
                    print(f"  - {path}")
                return 0

            started = common.now(cfg)
            state.setdefault("backup", {})["started_at"] = common.iso(started)

            if free_gb("/") < min_free:
                raise RuntimeError(f"ruang bebas < {min_free:.0f} GB")

            daily.mkdir(parents=True, exist_ok=True)
            weekly.mkdir(parents=True, exist_ok=True)
            os.chmod(root, 0o700)
            os.chmod(daily, 0o700)
            os.chmod(weekly, 0o700)

            staging = root / f".staging-{stamp}"
            if staging.exists():
                shutil.rmtree(staging)
            staging.mkdir(mode=0o700)

            try:
                # 1. Compose files
                for src in COMPOSE_FILES:
                    path = Path(src)
                    if not path.is_file():
                        warnings.append(f"compose tidak ditemukan: {src}")
                        continue
                    dest = staging / "compose" / path.parent.name / path.name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, dest)

                # 2. Env & konfigurasi
                for src in env_files():
                    path = Path(src)
                    try:
                        relative = path.relative_to("/home/server")
                    except ValueError:
                        relative = Path(path.name)
                    dest = staging / "env" / relative
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, dest)
                    os.chmod(dest, 0o600)

                # 3. Dockge (DB SQLite + script sinkronisasi)
                dockge_db = Path("/home/server/dockge/data/dockge.db")
                if dockge_db.is_file():
                    sqlite_backup(dockge_db, staging / "dockge" / "dockge.db")
                for extra in ("/home/server/dockge/docker-compose.yml", "/home/server/dockge/sync-stacks.sh"):
                    p = Path(extra)
                    if p.is_file():
                        shutil.copy2(p, staging / "dockge" / p.name)

                # 4. Sumber project (tanpa node_modules/cache/build)
                sources = [p for p in PROJECT_DIRS if Path(p).is_dir()]
                if sources:
                    excludes = list(EXCLUDES)
                    if not cfg.getboolean("backup", "include_git", fallback=False):
                        excludes.append(".git")
                    tar_paths(staging / "sources.tar", sources, excludes, warnings)

                # 5. Crafty (data game server, config)
                crafty_targets = []
                if cfg.getboolean("backup", "include_crafty_config", fallback=True):
                    crafty_targets.append("/home/server/homelab/crafty/docker/config")
                if cfg.getboolean("backup", "include_crafty_servers", fallback=False):
                    crafty_targets.append("/home/server/homelab/crafty/docker/servers")
                crafty_targets = [p for p in crafty_targets if Path(p).is_dir()]
                if crafty_targets:
                    tar_paths(
                        staging / "crafty.tar",
                        crafty_targets,
                        ["*/logs/*", "*.log"],
                        warnings,
                    )

                # 6. Volume orphan (opsional, hanya bila disetujui)
                if cfg.getboolean("backup", "include_htdocs_volume", fallback=False):
                    vol = "/var/lib/docker/volumes/htdocs_db_data/_data"
                    if Path(vol).is_dir():
                        tar_paths(staging / "htdocs-volume.tar", [vol], [], warnings)

                # 7. Tailscale state (butuh root; default mati)
                if cfg.getboolean("backup", "include_tailscale_state", fallback=False):
                    ts = "/home/server/homelab/tailscale/tailscale-state"
                    if Path(ts).is_dir():
                        tar_paths(staging / "tailscale-state.tar", [ts], [], warnings)

                # 8. Dump database
                db_results = {
                    "postgresql": dump_postgres(cfg, staging),
                    "mariadb": dump_mariadb(cfg, staging),
                }

                # 9. Manifest
                manifest = {
                    "created_at": common.iso(common.now(cfg)),
                    "hostname": os.uname().nodename,
                    "kernel": os.uname().release,
                    "compose_files": COMPOSE_FILES,
                    "symlinks": symlink_map(),
                    "databases": db_results,
                    "images": collect_images_manifest(),
                    "options": {
                        "include_crafty_config": cfg.getboolean("backup", "include_crafty_config", fallback=True),
                        "include_crafty_servers": cfg.getboolean("backup", "include_crafty_servers", fallback=False),
                        "include_git": cfg.getboolean("backup", "include_git", fallback=False),
                        "include_htdocs_volume": cfg.getboolean("backup", "include_htdocs_volume", fallback=False),
                        "include_tailscale_state": cfg.getboolean("backup", "include_tailscale_state", fallback=False),
                    },
                    "notes": [
                        "Backup ini berada di disk yang sama dengan data (bukan proteksi kegagalan disk).",
                        "Secret (.env) tersimpan di dalam arsip; jaga permission file.",
                    ],
                    "warnings": warnings,
                }
                with open(staging / "MANIFEST.json", "w", encoding="utf-8") as fh:
                    json.dump(manifest, fh, indent=2, ensure_ascii=False)
                    fh.write("\n")

                # 10. Arsipkan
                raw = root / f".tmp-{stamp}.tar"
                proc = subprocess.run(
                    ["tar", "-C", str(staging), "-cf", str(raw), "."],
                    capture_output=True, text=True, timeout=3600,
                )
                if proc.returncode != 0:
                    raise RuntimeError("tar gagal: " + (proc.stderr or "").strip()[:200])

                proc = subprocess.run(
                    ["zstd", "-19", "-T0", "--rm", "-q", "-o", str(target), str(raw)],
                    capture_output=True, text=True, timeout=3600,
                )
                if proc.returncode != 0:
                    raise RuntimeError("zstd gagal: " + (proc.stderr or "").strip()[:200])
                os.chmod(target, 0o600)

                # 11. Verifikasi
                proc = subprocess.run(["zstd", "-t", str(target)], capture_output=True, text=True, timeout=600)
                if proc.returncode != 0:
                    raise RuntimeError("verifikasi arsip gagal (zstd -t)")
                proc = subprocess.run(["tar", "--use-compress-program=zstd", "-tf", str(target)], capture_output=True, text=True, timeout=600)
                entries = len(proc.stdout.splitlines()) if proc.returncode == 0 else 0
                if proc.returncode != 0 or entries == 0:
                    raise RuntimeError("verifikasi arsip gagal (tar -tf)")

                sha = common.run(["sha256sum", str(target)], timeout=600).stdout.split()[0]
                target.with_suffix(target.suffix + ".sha256").write_text(f"{sha}  {target.name}\n", encoding="utf-8")
                os.chmod(target.with_suffix(target.suffix + ".sha256"), 0o600)

                # 12. Retensi + salinan mingguan (hardlink)
                weekly_copy = None
                if weekly_day in DAYS and DAYS[common.now(cfg).weekday()] == weekly_day:
                    weekly_copy = weekly / name
                    try:
                        os.link(target, weekly_copy)
                        os.link(target.with_suffix(target.suffix + ".sha256"), weekly_copy.with_suffix(weekly_copy.suffix + ".sha256"))
                    except OSError:
                        weekly_copy = None
                removed_daily = prune(daily, keep_daily)
                removed_weekly = prune(weekly, keep_weekly)

                size = target.stat().st_size
                duration = (common.now(cfg) - started).total_seconds()
                entry = state.setdefault("backup", {})
                entry.update(
                    {
                        "ok": True,
                        "finished_at": common.iso(common.now(cfg)),
                        "archive": str(target),
                        "size": size,
                        "sha256": sha,
                        "entries": entries,
                        "databases": db_results,
                        "duration_seconds": round(duration, 1),
                        "error": None,
                        "warnings": warnings,
                        "retention": {"daily": keep_daily, "weekly": keep_weekly},
                        "removed": removed_daily + removed_weekly,
                        "local_only": True,
                    }
                )
                common.save_state(cfg, state)

                db_note = ", ".join(
                    f"{name}: {'OK' if res.get('ok') else 'GAGAL'}"
                    for name, res in db_results.items()
                )
                text = (
                    "Backup Completed\n\n"
                    f"Archive : {target.name}\n"
                    f"Size    : {common.human_size(size)}\n"
                    f"Entries : {entries}\n"
                    f"Database: {db_note}\n"
                    f"Retention: {keep_daily} harian / {keep_weekly} mingguan\n"
                    f"Location: {daily}\n\n"
                    f"Server : {cfg.get('general', 'server_name', fallback='Arch Homelab')}\n"
                    f"Time   : {common.fmt_wib(common.now(cfg), cfg)}\n\n"
                    "WARNING: arsip berada di disk yang sama dengan data.\n"
                    "Ini BUKAN proteksi terhadap kegagalan disk."
                )
                if warnings:
                    text += "\n\nCatatan: " + "; ".join(warnings[:3])
                common.notify_or_log(
                    cfg, state, "backup-success", text,
                    common.fingerprint(["backup-ok", sha]),
                    repeat_hours=0,
                )

                print(f"Backup selesai: {target}")
                print(f"Ukuran        : {common.human_size(size)}")
                print(f"Entri         : {entries}")
                print(f"SHA256        : {sha}")
                print(f"Database      : {db_note}")
                if weekly_copy:
                    print(f"Salinan mingguan: {weekly_copy}")
                if removed_daily or removed_weekly:
                    print(f"Dihapus (retensi): {len(removed_daily) + len(removed_weekly)} arsip lama")
                for warn in warnings:
                    print(f"WARN: {warn}", file=sys.stderr)
                return 0 if all(r.get("ok") for r in db_results.values()) else 1

            finally:
                shutil.rmtree(staging, ignore_errors=True)
                raw = root / f".tmp-{stamp}.tar"
                if raw.exists():
                    raw.unlink()
    except Exception as exc:  # noqa: BLE001
        message = f"{type(exc).__name__}: {exc}"
        common.log(cfg, f"backup GAGAL: {message}")
        state.setdefault("backup", {}).update(
            {"ok": False, "finished_at": common.iso(common.now(cfg)), "error": message[:300]}
        )
        common.save_state(cfg, state)
        text = (
            "Backup Failed\n\n"
            f"Reason : {message[:300]}\n"
            f"Server : {cfg.get('general', 'server_name', fallback='Arch Homelab')}\n"
            f"Time   : {common.fmt_wib(common.now(cfg), cfg)}\n\n"
            "Data asli tidak diubah. Periksa log: homelab-manager logs"
        )
        common.notify_or_log(
            cfg, state, "backup-failure", text,
            common.fingerprint(["backup-fail", message[:200]]),
            repeat_hours=max(1, cfg.getint("notify", "failure_repeat_minutes", fallback=60) // 60),
        )
        print(f"backup gagal: {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
