"""Update results produced by the existing Arch/Docker checkers."""

from __future__ import annotations

from . import manager


def _status(ok, checked_at, error) -> str:
    if not checked_at:
        return "never"
    if ok:
        return "ok"
    return "error" if error else "failed"


def _arch() -> dict:
    raw = manager.state_section("arch")
    official = raw.get("official") or []
    aur = raw.get("aur") or []
    return {
        "checked_at": raw.get("checked_at"),
        "last_success_at": raw.get("last_success_at"),
        "ok": bool(raw.get("ok")),
        "status": _status(raw.get("ok"), raw.get("checked_at"), raw.get("error")),
        "official_count": raw.get("official_count", len(official)),
        "aur_count": raw.get("aur_count", len(aur)),
        "official": official,
        "aur": aur,
        "errors": raw.get("errors") or [],
        "error": raw.get("error"),
    }


def _docker() -> dict:
    raw = manager.state_section("docker")
    updates = raw.get("updates") or []
    up_to_date = raw.get("up_to_date") or []
    skipped = raw.get("skipped") or []
    return {
        "checked_at": raw.get("checked_at"),
        "last_success_at": raw.get("last_success_at"),
        "ok": bool(raw.get("ok")),
        "status": _status(raw.get("ok"), raw.get("checked_at"), raw.get("error")),
        "update_count": raw.get("update_count", len(updates)),
        "updates": updates,
        "up_to_date": up_to_date,
        "up_to_date_count": len(up_to_date),
        "skipped": skipped,
        "skipped_count": len(skipped),
        "errors": raw.get("errors") or [],
        "error": raw.get("error"),
    }


def snapshot() -> dict:
    state = manager.load_state()
    return {
        "arch": _arch(),
        "docker": _docker(),
        "state_error": state.get("_error"),
    }
