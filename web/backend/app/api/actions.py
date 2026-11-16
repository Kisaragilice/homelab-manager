"""POST /api/actions/* — allow-listed maintenance actions."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from ..schemas import BackupRequest
from ..services import runner

router = APIRouter(tags=["actions"])


def _start(kind: str, confirmed: bool = False):
    job, status, error = runner.start(kind, confirmed=confirmed)
    if error:
        raise HTTPException(status_code=status, detail=error)
    return JSONResponse(status_code=status, content={"job": job})


@router.post("/api/actions/check-arch")
def check_arch():
    return _start("check-arch")


@router.post("/api/actions/check-docker")
def check_docker():
    return _start("check-docker")


@router.post("/api/actions/check-all")
def check_all():
    return _start("check-all")


@router.post("/api/actions/backup")
def run_backup(payload: BackupRequest):
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="backup requires explicit confirmation")
    return _start("backup", confirmed=True)


@router.get("/api/actions")
def list_actions() -> dict:
    return runner.list_jobs()


@router.get("/api/actions/{job_id}")
def get_action(job_id: str) -> dict:
    job = runner.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return job
