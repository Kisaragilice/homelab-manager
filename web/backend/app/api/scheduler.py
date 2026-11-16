"""Scheduler API: timer status, validated schedule edits, enable/disable."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..schemas import SchedulePreviewRequest, ScheduleRequest, ToggleRequest
from ..services import scheduler_svc

router = APIRouter(tags=["scheduler"])


@router.get("/api/scheduler")
def get_scheduler() -> dict:
    return scheduler_svc.snapshot()


@router.post("/api/scheduler/{key}/preview")
def preview_schedule(key: str, payload: SchedulePreviewRequest) -> dict:
    try:
        return scheduler_svc.preview_schedule(key, payload.frequency, payload.time, payload.weekday)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/scheduler/{key}/schedule")
def save_schedule(key: str, payload: ScheduleRequest) -> dict:
    try:
        return scheduler_svc.apply_schedule(
            key, payload.frequency, payload.time, payload.weekday, payload.confirm
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/scheduler/{key}/toggle")
def toggle_timer(key: str, payload: ToggleRequest) -> dict:
    try:
        return scheduler_svc.set_enabled(key, payload.enabled, payload.confirm)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
