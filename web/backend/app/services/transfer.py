"""Streaming download tickets and validated backup uploads."""

from __future__ import annotations

import hashlib
import os
import pathlib
import re
import secrets
import threading
import time
from datetime import datetime, timezone

from ..config import active_backup_root, allowed_backup_root, get_settings
from . import audit, backups

TICKET_TTL = 120.0
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,200}\.tar\.zst$")
CHUNK = 1024 * 1024

_ticket_lock = threading.Lock()
_tickets: dict[str, tuple[pathlib.Path, float]] = {}


def issue_download_ticket(path: pathlib.Path) -> dict:
    token = secrets.token_urlsafe(32)
    with _ticket_lock:
        now = time.time()
        for key, (_, expiry) in list(_tickets.items()):
            if expiry < now:
                _tickets.pop(key, None)
        _tickets[token] = (path, now + TICKET_TTL)
    return {
        "ticket": token,
        "url": f"api/backups/download?ticket={token}",
        "expires_in": int(TICKET_TTL),
    }


def consume_download_ticket(token: str) -> pathlib.Path | None:
    if not token:
        return None
    with _ticket_lock:
        entry = _tickets.pop(token, None)
    if not entry:
        return None
    path, expiry = entry
    if expiry < time.time():
        return None
    try:
        resolved = path.resolve()
    except OSError:
        return None
    if not resolved.is_file():
        return None
    root = active_backup_root()
    if not allowed_backup_root(root):
        return None
    try:
        resolved.relative_to(root)
    except ValueError:
        return None
    return resolved


def _safe_name(filename: str) -> str:
    if not filename:
        raise ValueError("nama file wajib diisi")
    base = pathlib.PurePosixPath(filename.replace("\\", "/")).name
    if base != filename or "/" in filename or "\\" in filename:
        raise ValueError("nama file tidak boleh memuat path")
    if not _NAME_RE.match(base):
        raise ValueError("nama file harus berbentuk backup-*.tar.zst (huruf, angka, titik, - dan _)")
    return base


def cleanup_stale_temp(max_age: float = 3600.0) -> None:
    root = active_backup_root()
    try:
        entries = list((root / "daily").iterdir())
    except OSError:
        return
    now = time.time()
    for entry in entries:
        if not entry.name.startswith(".upload-") or not entry.name.endswith(".part"):
            continue
        try:
            if now - entry.stat().st_mtime > max_age:
                entry.unlink()
        except OSError:
            pass


def store_upload(
    temp_path: pathlib.Path,
    filename: str,
    confirm_overwrite: bool = False,
) -> dict:
    """Validate and atomically place an already-streamed upload."""
    try:
        name = _safe_name(filename)
    except ValueError:
        temp_path.unlink(missing_ok=True)
        raise
    settings = get_settings()
    root = active_backup_root()
    if not allowed_backup_root(root):
        temp_path.unlink(missing_ok=True)
        raise ValueError("lokasi backup aktif tidak berada di daftar yang diizinkan")
    daily = root / "daily"
    try:
        daily.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as exc:
        temp_path.unlink(missing_ok=True)
        raise ValueError(f"tidak dapat menyiapkan direktori backup: {exc}") from exc

    try:
        size = temp_path.stat().st_size
    except OSError as exc:
        temp_path.unlink(missing_ok=True)
        raise ValueError(f"upload tidak lengkap: {exc}") from exc
    if size <= 0:
        temp_path.unlink(missing_ok=True)
        raise ValueError("file upload kosong")
    if size > settings.upload_max_mb * 1024 * 1024:
        temp_path.unlink(missing_ok=True)
        raise ValueError(f"ukuran file melebihi batas {settings.upload_max_mb} MB")

    try:
        summary = backups.inspect_archive(temp_path)
    except ValueError:
        temp_path.unlink(missing_ok=True)
        raise

    destination = daily / name
    if destination.exists() and not confirm_overwrite:
        temp_path.unlink(missing_ok=True)
        raise FileExistsError(f"{name} sudah ada — konfirmasi penimpaan diperlukan")

    digest = hashlib.sha256()
    with temp_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    sha = digest.hexdigest()

    try:
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, destination)
        sidecar = destination.with_name(destination.name + ".sha256")
        tmp_sidecar = sidecar.with_suffix(".sha256.tmp")
        tmp_sidecar.write_text(f"{sha}  {destination.name}\n", encoding="utf-8")
        os.chmod(tmp_sidecar, 0o600)
        os.replace(tmp_sidecar, sidecar)
    except OSError as exc:
        temp_path.unlink(missing_ok=True)
        raise ValueError(f"gagal menyimpan upload: {exc}") from exc

    audit.record(
        "backup-upload",
        name=name,
        size=size,
        sha256=sha,
        overwritten=bool(confirm_overwrite and destination.exists()),
    )
    return {
        "name": name,
        "kind": "daily",
        "size": size,
        "size_human": backups._human_size(size),
        "sha256": sha,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "archive": summary,
    }
