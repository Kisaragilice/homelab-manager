"""GET /api/system and /api/system/history"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ..services import metrics, system

router = APIRouter(tags=["system"])
_store: metrics.MetricsStore | None = None


def bind_store(store: metrics.MetricsStore) -> None:
    global _store
    _store = store


@router.get("/api/system")
def get_system() -> dict:
    return system.snapshot()


@router.get("/api/system/history")
def get_history(range: str = Query("1h", alias="range")) -> dict:
    if range not in metrics.RANGES:
        raise HTTPException(status_code=422, detail="range must be one of: 1h, 6h, 24h")
    if _store is None:
        return {"available": False, "reason": "metrics store not ready", "points": []}
    return _store.series(range)
