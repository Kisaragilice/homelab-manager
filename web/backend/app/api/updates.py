"""GET /api/updates — results from the existing checkers."""

from __future__ import annotations

from fastapi import APIRouter

from ..services import updates

router = APIRouter(tags=["updates"])


@router.get("/api/updates")
def get_updates() -> dict:
    return updates.snapshot()
