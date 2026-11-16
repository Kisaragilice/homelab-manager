"""Read-only access to the existing maintenance state file."""

from __future__ import annotations

import json
import threading

from ..config import STATE_FILE

_lock = threading.Lock()
_cache: tuple[float, dict] | None = None


def load_state() -> dict:
    """Return the parsed ``state/state.json`` (cached by mtime)."""
    global _cache
    try:
        mtime = STATE_FILE.stat().st_mtime
    except OSError:
        return {"_error": "state file not found"}

    with _lock:
        if _cache and _cache[0] == mtime:
            return _cache[1]
        try:
            with STATE_FILE.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
            if not isinstance(data, dict):
                data = {"_error": "state file has unexpected structure"}
        except (OSError, json.JSONDecodeError) as exc:
            data = {"_error": f"state file unreadable: {exc}"}
        _cache = (mtime, data)
        return data


def state_section(name: str) -> dict:
    section = load_state().get(name)
    return section if isinstance(section, dict) else {}


def notifications() -> dict:
    section = load_state().get("notifications")
    return section if isinstance(section, dict) else {}


def telegram_errors() -> list:
    section = load_state().get("telegram_errors")
    return section if isinstance(section, list) else []
