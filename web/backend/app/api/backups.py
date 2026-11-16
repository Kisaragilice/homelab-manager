"""Backup administration API: storage, retention, delete, transfer, restore."""

from __future__ import annotations

import json
import re
import uuid

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse

from ..config import DATA_DIR, active_backup_root, allowed_backup_root, get_settings
from ..schemas import (
    DeleteRequest,
    RestorePreviewRequest,
    RestoreRequest,
    RetentionRequest,
    StorageRequest,
)
from ..services import backups, restore, transfer

router = APIRouter(tags=["backups"])
_JOB_RE = re.compile(r"^[0-9a-f]{12}$")


@router.get("/api/backups")
def get_backups() -> dict:
    return backups.snapshot()


@router.get("/api/backups/storage")
def get_storage() -> dict:
    return backups.storage_snapshot()


@router.post("/api/backups/storage")
def change_storage(payload: StorageRequest) -> dict:
    try:
        return backups.set_storage(payload.root, payload.subdir, payload.confirm)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"gagal menulis konfigurasi: {exc}") from exc


@router.post("/api/backups/retention")
def change_retention(payload: RetentionRequest) -> dict:
    try:
        return backups.set_retention(
            payload.keep_daily, payload.keep_weekly, payload.weekly_day, payload.confirm
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"gagal menulis konfigurasi: {exc}") from exc


@router.post("/api/backups/delete")
def delete_backup(payload: DeleteRequest) -> dict:
    try:
        return backups.delete_archive(
            payload.kind,
            payload.name,
            payload.confirm_name,
            payload.confirm_size,
            payload.confirm,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/backups/{kind}/{name}/download-ticket")
def download_ticket(kind: str, name: str) -> dict:
    try:
        path = backups.resolve_archive(kind, name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return transfer.issue_download_ticket(path)


@router.get("/api/backups/download")
def download(ticket: str = Query(..., min_length=8)) -> FileResponse:
    path = transfer.consume_download_ticket(ticket)
    if path is None:
        raise HTTPException(status_code=404, detail="tautan download tidak valid atau kedaluwarsa")
    return FileResponse(path, media_type="application/zstd", filename=path.name)


@router.post("/api/backups/upload", status_code=201)
async def upload(
    request: Request,
    filename: str = Query(..., min_length=1, max_length=255),
    confirm_overwrite: bool = Query(False),
) -> dict:
    settings = get_settings()
    root = active_backup_root()
    if not allowed_backup_root(root):
        raise HTTPException(status_code=400, detail="lokasi backup aktif tidak berada di daftar yang diizinkan")
    daily = root / "daily"
    try:
        daily.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"tidak dapat menyiapkan direktori backup: {exc}") from exc

    transfer.cleanup_stale_temp()
    temp = daily / f".upload-{uuid.uuid4().hex}.part"
    limit = settings.upload_max_mb * 1024 * 1024
    total = 0
    try:
        with temp.open("wb") as handle:
            async for chunk in request.stream():
                if not chunk:
                    continue
                total += len(chunk)
                if total > limit:
                    raise HTTPException(
                        status_code=413,
                        detail=f"ukuran file melebihi batas {settings.upload_max_mb} MB",
                    )
                handle.write(chunk)
    except HTTPException:
        temp.unlink(missing_ok=True)
        raise
    except OSError as exc:
        temp.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"gagal menulis upload: {exc}") from exc

    try:
        return transfer.store_upload(temp, filename, confirm_overwrite)
    except FileExistsError as exc:
        temp.unlink(missing_ok=True)
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        temp.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        temp.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"gagal menyimpan upload: {exc}") from exc


@router.post("/api/backups/restore/preview")
def restore_preview(payload: RestorePreviewRequest) -> dict:
    try:
        return restore.preview(payload.kind, payload.name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/backups/restore")
def start_restore(payload: RestoreRequest) -> dict:
    job, status, error = restore.start(
        payload.token, payload.confirm, payload.restore_databases, payload.acknowledge_overwrite
    )
    if error:
        raise HTTPException(status_code=status, detail=error)
    return {"job": job}


@router.get("/api/backups/restore/{job_id}/report")
def restore_report(job_id: str) -> dict:
    if not _JOB_RE.match(job_id):
        raise HTTPException(status_code=400, detail="id job tidak valid")
    path = DATA_DIR / "restore" / job_id / "report.json"
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=404, detail="laporan restore belum tersedia") from None
    if not isinstance(data, dict):
        raise HTTPException(status_code=500, detail="laporan restore tidak valid")
    return data
