"""GET /api/settings — safe, read-only configuration view."""

from __future__ import annotations

from fastapi import APIRouter

from ..services import settings_svc

router = APIRouter(tags=["settings"])


@router.get("/api/settings")
def get_settings() -> dict:
    return settings_svc.snapshot()
