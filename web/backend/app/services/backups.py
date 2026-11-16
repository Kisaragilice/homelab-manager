"""Backup archive listing, verification and safe administration.

This module never runs a second backup engine.  It only reads archives,
rewrites non-secret keys in ``config/manager.conf`` and deletes files that are
inside the currently configured backup root.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import shutil
import tarfile
import threading
from datetime import datetime, timezone

from ..config import (
    PROJECT_ROOT,
    active_backup_root,
    allowed_backup_root,
    backup_roots,
    config_value,
    get_settings,
    write_manager_values,
)
from . import audit, manager

_lock = threading.Lock()
_verify_cache: dict[str, tuple[int, int, dict]] = {}
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,200}\.tar\.zst$")
_SUBDIR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_KINDS = ("daily", "weekly")
_LAST_MANIFEST: dict[str, dict] = {}

MAX_ARCHIVE_BYTES = 8 * 1024**3        # compressed archive ceiling
MAX_UNCOMPRESSED_BYTES = 40 * 1024**3  # expanded ceiling (zip-bomb guard)
MAX_ENTRIES = 200_000
MAX_DEPTH = 16


def _human_size(num: int | None) -> str:
    if num is None:
        return "—"
    value = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.2f} {unit}"
        value /= 1024
    return f"{value:.2f} TB"


def _sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _expected_hash(sidecar: pathlib.Path) -> str | None:
    try:
        text = sidecar.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for token in text.split():
        if re.fullmatch(r"[0-9a-fA-F]{64}", token):
            return token.lower()
    return None


def _verify(path: pathlib.Path) -> dict:
    try:
        stat = path.stat()
    except OSError as exc:
        return {"status": "error", "error": str(exc)}
    sidecar = path.with_name(path.name + ".sha256")
    key = str(path)
    with _lock:
        cached = _verify_cache.get(key)
        if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
            return cached[2]

    if not sidecar.is_file():
        result = {"status": "missing_sidecar"}
    else:
        expected = _expected_hash(sidecar)
        if not expected:
            result = {"status": "invalid_sidecar"}
        else:
            try:
                actual = _sha256(path)
            except OSError as exc:
                result = {"status": "error", "error": str(exc)}
            else:
                result = {
                    "status": "verified" if actual == expected else "mismatch",
                    "expected": expected,
                    "actual": actual,
                }
    with _lock:
        _verify_cache[key] = (stat.st_mtime_ns, stat.st_size, result)
    return result


def _collect(directory: pathlib.Path, kind: str) -> list[dict]:
    items: list[dict] = []
    try:
        entries = list(directory.iterdir())
    except OSError:
        return items
    for path in entries:
        if not path.is_file() or not _NAME_RE.match(path.name):
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        verification = _verify(path)
        items.append(
            {
                "name": path.name,
                "kind": kind,
                "size": stat.st_size,
                "size_human": _human_size(stat.st_size),
                "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                "sha256": verification,
                "hardlinked": stat.st_nlink > 1,
                "over_retention": False,
            }
        )
    return items


def _config_int(key: str, default: int) -> int:
    try:
        return int(config_value("backup", key, str(default)))
    except (TypeError, ValueError):
        return default


def _mark_retention(items: list[dict], keep: int) -> int:
    ordered = sorted(items, key=lambda item: item["created_at"], reverse=True)
    over = 0
    for index, item in enumerate(ordered):
        item["over_retention"] = keep >= 0 and index >= keep
        if item["over_retention"]:
            over += 1
    return over


def snapshot() -> dict:
    root = active_backup_root()
    daily = _collect(root / "daily", "daily")
    weekly = _collect(root / "weekly", "weekly")
    keep_daily = _config_int("keep_daily", 7)
    keep_weekly = _config_int("keep_weekly", 4)
    over_daily = _mark_retention(daily, keep_daily)
    over_weekly = _mark_retention(weekly, keep_weekly)
    history = sorted(daily + weekly, key=lambda item: item["created_at"], reverse=True)

    total_size = sum(item["size"] for item in history)
    summary = {"verified": 0, "mismatch": 0, "missing": 0, "error": 0}
    for item in history:
        status = item["sha256"].get("status")
        if status == "verified":
            summary["verified"] += 1
        elif status == "mismatch":
            summary["mismatch"] += 1
        elif status in ("missing_sidecar", "invalid_sidecar"):
            summary["missing"] += 1
        else:
            summary["error"] += 1

    state = manager.state_section("backup")
    return {
        "latest": history[0] if history else None,
        "history": history,
        "counts": {
            "daily": len(daily),
            "weekly": len(weekly),
            "total": len(history),
            "over_retention": over_daily + over_weekly,
        },
        "retention": {
            "daily": keep_daily,
            "weekly": keep_weekly,
            "weekly_day": config_value("backup", "weekly_day", "sunday"),
            "over_daily": over_daily,
            "over_weekly": over_weekly,
        },
        "verification": summary,
        "total_size": total_size,
        "total_size_human": _human_size(total_size),
        "local_only": True,
        "warning": "Backup hanya tersimpan di disk lokal server ini — bukan proteksi terhadap kegagalan disk.",
        "root": str(root),
        "last_run": {
            "started_at": state.get("started_at"),
            "finished_at": state.get("finished_at"),
            "ok": state.get("ok"),
            "archive": pathlib.Path(state.get("archive") or "").name or None,
            "size": state.get("size"),
            "size_human": _human_size(state.get("size")) if state.get("size") else None,
            "duration_seconds": state.get("duration_seconds"),
            "entries": state.get("entries"),
            "error": state.get("error"),
            "warnings": state.get("warnings") or [],
            "databases": state.get("databases") or {},
        },
    }


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------
def _disk_for(path: pathlib.Path) -> dict:
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        usage = shutil.disk_usage(probe)
    except OSError:
        return {"total": None, "used": None, "free": None, "percent": None}
    return {
        "total": usage.total,
        "used": usage.used,
        "free": usage.free,
        "percent": round(100.0 * usage.used / usage.total, 1) if usage.total else None,
    }


def _writable(path: pathlib.Path) -> bool:
    if not path.is_dir():
        return False
    probe = path / f".write-test-{os.getpid()}"
    try:
        with probe.open("xb"):
            pass
        probe.unlink()
        return True
    except OSError:
        try:
            probe.unlink()
        except OSError:
            pass
        return False


def storage_snapshot() -> dict:
    active = active_backup_root()
    allowed = backup_roots()
    roots = []
    for root in allowed:
        roots.append(
            {
                "path": str(root),
                "label": str(root),
                "exists": root.is_dir(),
                "writable": _writable(root),
                "active": str(active) == str(root) or str(active).startswith(str(root) + os.sep),
                "disk": _disk_for(root),
            }
        )
    active_allowed = allowed_backup_root(active)
    active_disk = _disk_for(active)
    settings = get_settings()
    usage_bytes = 0
    for kind in _KINDS:
        for item in _collect(active / kind, kind):
            usage_bytes += item["size"]
    return {
        "root": str(active),
        "root_config_value": config_value("backup", "backup_root", "backups"),
        "inside_project": str(active).startswith(str(PROJECT_ROOT) + os.sep) or active == PROJECT_ROOT,
        "exists": active.is_dir(),
        "writable": _writable(active),
        "allowed": active_allowed,
        "managed_by_allowlist": active_allowed,
        "disk": active_disk,
        "backup_bytes": usage_bytes,
        "backup_bytes_human": _human_size(usage_bytes),
        "allowed_roots": roots,
        "upload_max_mb": settings.upload_max_mb,
        "note": (
            "Direktori penyimpanan harus berada di salah satu root yang diizinkan "
            "(HM_WEB_BACKUP_ROOTS). Dashboard tidak mengubah mount atau permission storage."
        ),
    }


def _validate_location(root_value: str, subdir: str | None) -> pathlib.Path:
    allowed = backup_roots()
    try:
        requested = pathlib.Path(root_value).expanduser().resolve()
    except OSError as exc:
        raise ValueError(f"lokasi tidak valid: {exc}") from exc
    if requested not in allowed:
        raise ValueError("root penyimpanan tidak ada di daftar yang diizinkan")

    target = requested
    if subdir:
        subdir = subdir.strip()
        if not _SUBDIR_RE.match(subdir) or subdir in (".", ".."):
            raise ValueError("nama subdirektori hanya boleh huruf, angka, titik, garis bawah, atau strip")
        target = (requested / subdir).resolve()
        try:
            target.relative_to(requested)
        except ValueError as exc:
            raise ValueError("subdirektori keluar dari root yang diizinkan") from exc

    if not requested.is_dir():
        raise ValueError(f"root penyimpanan tidak tersedia: {requested}")
    if target.exists() and not target.is_dir():
        raise ValueError("lokasi tujuan bukan direktori")
    return target


def set_storage(root_value: str, subdir: str | None = None, confirm: bool = False) -> dict:
    if not confirm:
        raise ValueError("perubahan lokasi backup memerlukan konfirmasi")
    target = _validate_location(root_value, subdir)
    try:
        target.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as exc:
        raise ValueError(f"tidak dapat membuat direktori backup: {exc}") from exc
    if not _writable(target):
        raise ValueError(f"direktori tidak dapat ditulis: {target}")

    stored = str(target.relative_to(PROJECT_ROOT)) if target.is_relative_to(PROJECT_ROOT) else str(target)
    previous = config_value("backup", "backup_root", "backups")
    write_manager_values("backup", {"backup_root": stored})
    audit.record("backup-storage", previous=previous, current=stored)
    return {
        "root": str(target),
        "config_value": stored,
        "previous": previous,
        "disk": _disk_for(target),
        "reload_note": (
            "backup_root diubah di config/manager.conf. Backup berikutnya (manual atau timer) "
            "akan menulis ke lokasi baru. Arsip lama tidak dipindahkan."
        ),
    }


# ---------------------------------------------------------------------------
# Retention
# ---------------------------------------------------------------------------
def set_retention(
    keep_daily: int,
    keep_weekly: int,
    weekly_day: str | None = None,
    confirm: bool = False,
) -> dict:
    if not confirm:
        raise ValueError("perubahan retensi memerlukan konfirmasi")
    if not 0 <= keep_daily <= 365:
        raise ValueError("keep_daily harus antara 0 dan 365")
    if not 0 <= keep_weekly <= 365:
        raise ValueError("keep_weekly harus antara 0 dan 365")
    updates = {"keep_daily": str(keep_daily), "keep_weekly": str(keep_weekly)}
    if weekly_day:
        day = weekly_day.strip().lower()
        if day not in {
            "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
        }:
            raise ValueError("weekly_day tidak valid")
        updates["weekly_day"] = day
    previous = {
        "keep_daily": _config_int("keep_daily", 7),
        "keep_weekly": _config_int("keep_weekly", 4),
        "weekly_day": config_value("backup", "weekly_day", "sunday"),
    }
    write_manager_values("backup", updates)
    audit.record("backup-retention", previous=previous, current=updates)
    return {
        "retention": {
            "daily": keep_daily,
            "weekly": keep_weekly,
            "weekly_day": updates.get("weekly_day", previous["weekly_day"]),
        },
        "previous": previous,
        "prune_note": (
            "Engine backup yang sudah ada memangkas arsip melebihi retensi secara otomatis "
            "pada backup berikutnya. Dashboard tidak menghapus apa pun sekarang."
        ),
    }


# ---------------------------------------------------------------------------
# Archive path resolution + delete
# ---------------------------------------------------------------------------
def resolve_archive(kind: str, name: str) -> pathlib.Path:
    if kind not in _KINDS:
        raise ValueError("jenis backup tidak valid")
    if not _NAME_RE.match(name or ""):
        raise ValueError("nama file backup tidak valid")
    root = active_backup_root()
    if not allowed_backup_root(root):
        raise ValueError("lokasi backup aktif tidak berada di daftar yang diizinkan")
    candidate = (root / kind / name).resolve()
    try:
        candidate.relative_to((root / kind).resolve())
    except ValueError as exc:
        raise ValueError("path backup keluar dari direktori yang diizinkan") from exc
    if not candidate.is_file():
        raise FileNotFoundError("backup tidak ditemukan")
    return candidate


def delete_archive(
    kind: str,
    name: str,
    confirm_name: str,
    confirm_size: int,
    confirm: bool = False,
) -> dict:
    if not confirm:
        raise ValueError("penghapusan memerlukan konfirmasi")
    path = resolve_archive(kind, name)
    if confirm_name != name:
        raise ValueError("nama konfirmasi tidak cocok")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ValueError(f"tidak dapat membaca file: {exc}") from exc
    if int(confirm_size) != int(size):
        raise ValueError("ukuran konfirmasi tidak cocok — file mungkin berubah")
    sidecar = path.with_name(path.name + ".sha256")
    try:
        path.unlink()
        if sidecar.is_file():
            sidecar.unlink()
    except OSError as exc:
        raise ValueError(f"gagal menghapus: {exc}") from exc
    audit.record("backup-delete", kind=kind, name=name, size=size)
    return {"deleted": name, "kind": kind, "size": size, "size_human": _human_size(size)}


# ---------------------------------------------------------------------------
# Archive inspection (shared by upload + restore preview)
# ---------------------------------------------------------------------------
def _normalize_member(name: str) -> str:
    value = name.replace("\\", "/")
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise ValueError(f"entri arsip memakai path absolut: {name[:120]}")
    parts = [part for part in value.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise ValueError(f"entri arsip memuat path traversal: {name[:120]}")
    if len(parts) > MAX_DEPTH:
        raise ValueError("struktur arsip terlalu dalam")
    return "/".join(parts)


def inspect_archive(path: pathlib.Path) -> dict:
    """Validate zstd integrity, tar structure and the expected layout.

    Raises ``ValueError`` with a human-readable reason when the archive is not
    safe to store or restore.
    """
    try:
        from compression import zstd
    except ImportError as exc:  # pragma: no cover - Python < 3.14
        raise ValueError("modul zstd Python tidak tersedia") from exc

    try:
        raw_size = path.stat().st_size
    except OSError as exc:
        raise ValueError(f"tidak dapat membaca arsip: {exc}") from exc
    if raw_size <= 0:
        raise ValueError("arsip kosong")
    if raw_size > MAX_ARCHIVE_BYTES:
        raise ValueError("arsip melebihi batas ukuran yang diizinkan")

    entries = 0
    uncompressed = 0
    top_level: set[str] = set()
    manifest: dict | None = None
    files: list[str] = []

    try:
        with zstd.ZstdFile(path, "rb") as compressed:
            with tarfile.open(fileobj=compressed, mode="r|") as archive:
                for member in archive:
                    entries += 1
                    if entries > MAX_ENTRIES:
                        raise ValueError("arsip memuat terlalu banyak entri")
                    normalized = _normalize_member(member.name)
                    if member.issym() or member.islnk():
                        raise ValueError("arsip memuat symlink/hardlink yang tidak diizinkan")
                    if member.ischr() or member.isblk() or member.isfifo():
                        raise ValueError("arsip memuat device/fifo yang tidak diizinkan")
                    if not (member.isdir() or member.isfile()):
                        raise ValueError(f"tipe entri arsip tidak didukung: {member.name[:80]}")
                    if member.isfile():
                        uncompressed += member.size
                        if uncompressed > MAX_UNCOMPRESSED_BYTES:
                            raise ValueError("arsip melebihi batas ukuran hasil ekstraksi")
                    if not normalized:
                        continue
                    top_level.add(normalized.split("/", 1)[0])
                    if member.isfile():
                        files.append(normalized)
                        if normalized == "MANIFEST.json" and manifest is None:
                            handle = archive.extractfile(member)
                            if handle is not None:
                                blob = handle.read(1024 * 1024)
                                try:
                                    parsed = json.loads(blob.decode("utf-8"))
                                    if isinstance(parsed, dict):
                                        manifest = parsed
                                except (UnicodeDecodeError, json.JSONDecodeError):
                                    raise ValueError("MANIFEST.json tidak dapat dibaca")
    except ValueError:
        raise
    except Exception as exc:  # zstd/tar errors -> invalid archive
        raise ValueError(f"arsip rusak atau bukan tar.zst yang valid: {type(exc).__name__}") from exc

    if entries == 0:
        raise ValueError("arsip tidak memuat entri")
    if manifest is None:
        raise ValueError("MANIFEST.json tidak ditemukan di root arsip")
    known = {"compose", "env", "dockge", "sources.tar", "crafty.tar", "databases"}
    if not (top_level & known):
        raise ValueError("struktur arsip tidak dikenali (tidak ada komponen backup)")
    if "created_at" not in manifest:
        raise ValueError("MANIFEST.json tidak memuat created_at")

    summary = {
        "entries": entries,
        "uncompressed_bytes": uncompressed,
        "uncompressed_human": _human_size(uncompressed),
        "compressed_bytes": raw_size,
        "compressed_human": _human_size(raw_size),
        "top_level": sorted(top_level),
        "files": len(files),
        "file_list": files[:500],
        "file_list_truncated": len(files) > 500,
        "created_at": manifest.get("created_at"),
        "hostname": manifest.get("hostname"),
        "manifest": _public_manifest(manifest),
    }
    _LAST_MANIFEST[str(path)] = manifest
    return summary


def _public_manifest(manifest: dict) -> dict:
    """Expose only safe, non-secret manifest fields to the browser."""
    databases = manifest.get("databases") or {}
    db_view = {}
    if isinstance(databases, dict):
        for key, value in databases.items():
            if isinstance(value, dict):
                db_view[key] = {
                    "ok": bool(value.get("ok")),
                    "file": pathlib.Path(str(value.get("file") or "")).name or None,
                    "bytes": value.get("bytes"),
                    "error": value.get("error"),
                }
    return {
        "created_at": manifest.get("created_at"),
        "hostname": manifest.get("hostname"),
        "kernel": manifest.get("kernel"),
        "compose_files": manifest.get("compose_files") or [],
        "databases": db_view,
        "warnings": manifest.get("warnings") or [],
        "options": {
            key: bool(value)
            for key, value in (manifest.get("options") or {}).items()
            if key
            in {
                "include_crafty_config",
                "include_crafty_servers",
                "include_git",
                "include_htdocs_volume",
                "include_tailscale_state",
            }
        },
    }


def manifest_for(path: pathlib.Path) -> dict | None:
    return _LAST_MANIFEST.get(str(path))
