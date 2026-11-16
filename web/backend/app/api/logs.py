"""GET /api/logs — only logs/manager.log, filtered server-side."""

from __future__ import annotations

from fastapi import APIRouter, Query

from ..services import logs_index

router = APIRouter(tags=["logs"])


@router.get("/api/logs")
def get_logs(
    category: str | None = Query(None, pattern="^(arch|docker|backup|report|telegram|system)$"),
    level: str | None = Query(None, pattern="^(info|warn|error)$"),
    q: str | None = Query(None, max_length=120),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict:
    return logs_index.query(category=category, level=level, text=q, limit=limit, offset=offset)
