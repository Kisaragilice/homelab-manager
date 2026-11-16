"""systemd user timer status and safe schedule administration.

Only the four Homelab Manager units below can ever be touched.  Schedule edits
are written as drop-ins (``50-dashboard.conf``) so the base unit files stay
untouched, and ``dockge-sync-stacks`` is never referenced.
"""

from __future__ import annotations

import os
import pathlib
import re
import threading
from datetime import datetime, timezone

from ..config import SYSTEMD_USER_DIR, config_value, get_settings
from . import audit, commands

UNITS = [
    ("homelab-manager-arch.timer", "homelab-manager-arch.service", "Arch Linux updates", "arch"),
    ("homelab-manager-docker.timer", "homelab-manager-docker.service", "Docker image updates", "docker"),
    ("homelab-manager-backup.timer", "homelab-manager-backup.service", "Daily backup", "backup"),
    ("homelab-manager-report.timer", "homelab-manager-report.service", "Weekly report", "report"),
]

_BY_KEY = {item[3]: item for item in UNITS}
_CAL_RE = re.compile(r"OnCalendar=([^;]+);")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_SYSTEMD_DAYS = {
    "monday": "Mon",
    "tuesday": "Tue",
    "wednesday": "Wed",
    "thursday": "Thu",
    "friday": "Fri",
    "saturday": "Sat",
    "sunday": "Sun",
}
_DROPIN_NAME = "50-dashboard.conf"

_lock = threading.Lock()


def _epoch(value: str | None) -> int | None:
    if not value:
        return None
    value = value.strip()
    if value.startswith("@"):
        try:
            return int(value[1:])
        except ValueError:
            return None
    return None


def _show(unit: str, props: list[str]) -> dict:
    result = commands.run(
        ["systemctl", "--user", "show", unit, "--timestamp=unix", *[f"--property={p}" for p in props]],
        timeout=8,
    )
    data: dict[str, str] = {}
    if result["ok"]:
        for line in result["stdout"].splitlines():
            key, _, value = line.partition("=")
            data[key] = value
    return data


def _dropin_path(unit: str) -> pathlib.Path:
    return SYSTEMD_USER_DIR / f"{unit}.d" / _DROPIN_NAME


def _parse_calendar(calendar: str | None) -> dict:
    """Best-effort parse of the two supported calendar shapes."""
    if not calendar:
        return {"frequency": None, "time": None, "weekday": None}
    text = calendar.strip()
    match = re.match(r"^([A-Z][a-z]{2})\s+\*-\*-\*\s+(\d{2}):(\d{2})(?::\d{2})?(?:\s+\S+)?$", text)
    if match:
        day = match.group(1).lower()
        weekday = next((name for name, short in _SYSTEMD_DAYS.items() if short.lower() == day), None)
        return {
            "frequency": "weekly",
            "time": f"{match.group(2)}:{match.group(3)}",
            "weekday": weekday,
        }
    match = re.match(r"^\*-\*-\*\s+(\d{2}):(\d{2})(?::\d{2})?(?:\s+\S+)?$", text)
    if match:
        return {"frequency": "daily", "time": f"{match.group(1)}:{match.group(2)}", "weekday": None}
    return {"frequency": None, "time": None, "weekday": None}


def validate_schedule(frequency: str, time_value: str, weekday: str | None) -> dict:
    if frequency not in ("daily", "weekly"):
        raise ValueError("frekuensi harus daily atau weekly")
    if not _TIME_RE.match((time_value or "").strip()):
        raise ValueError("waktu harus dalam format HH:MM (00:00–23:59)")
    timezone_name = config_value("general", "timezone", "Asia/Jakarta") or "Asia/Jakarta"
    hour, minute = time_value.strip().split(":")

    if frequency == "weekly":
        day = (weekday or "").strip().lower()
        if day not in _WEEKDAYS:
            raise ValueError("hari harus salah satu dari senin–minggu")
        calendar = f"{_SYSTEMD_DAYS[day]} *-*-* {hour}:{minute}:00 {timezone_name}"
    else:
        day = None
        calendar = f"*-*-* {hour}:{minute}:00 {timezone_name}"

    return {
        "frequency": frequency,
        "time": f"{hour}:{minute}",
        "weekday": day,
        "calendar": calendar,
        "timezone": timezone_name,
        "summary": (
            f"Setiap hari pukul {hour}:{minute}"
            if frequency == "daily"
            else f"Setiap {day} pukul {hour}:{minute}"
        ),
        "note": "Waktu mengikuti timezone sistem maintenance; timezone tidak diubah.",
    }


def _unit(key: str):
    unit = _BY_KEY.get(key)
    if not unit:
        raise ValueError("timer tidak dikenal atau bukan milik Homelab Manager")
    return unit


def preview_schedule(key: str, frequency: str, time_value: str, weekday: str | None) -> dict:
    unit, _, label, _ = _unit(key)
    info = _show(unit, ["TimersCalendar", "UnitFileState", "ActiveState"])
    calendar_match = _CAL_RE.search(info.get("TimersCalendar", ""))
    current = calendar_match.group(1).strip() if calendar_match else None
    proposed = validate_schedule(frequency, time_value, weekday)
    return {
        "key": key,
        "unit": unit,
        "label": label,
        "current": current,
        "current_parsed": _parse_calendar(current),
        "proposed": proposed,
        "dropin": str(_dropin_path(unit)),
        "confirmation": f"Ubah jadwal {label} menjadi {proposed['summary']}?",
    }


def apply_schedule(
    key: str,
    frequency: str,
    time_value: str,
    weekday: str | None,
    confirm: bool = False,
) -> dict:
    if not confirm:
        raise ValueError("perubahan jadwal memerlukan konfirmasi")
    unit, _, label, _ = _unit(key)
    proposed = validate_schedule(frequency, time_value, weekday)

    info = _show(unit, ["TimersCalendar", "ActiveState", "UnitFileState"])
    calendar_match = _CAL_RE.search(info.get("TimersCalendar", ""))
    previous = calendar_match.group(1).strip() if calendar_match else None

    path = _dropin_path(unit)
    content = (
        "# Managed by the Homelab Manager dashboard.\n"
        "# Overrides OnCalendar without editing the base unit file.\n"
        "[Timer]\n"
        "OnCalendar=\n"
        f"OnCalendar={proposed['calendar']}\n"
    )
    with _lock:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".conf.tmp")
            tmp.write_text(content, encoding="utf-8")
            os.chmod(tmp, 0o644)
            os.replace(tmp, path)
        except OSError as exc:
            raise ValueError(f"tidak dapat menulis drop-in timer: {exc}") from exc

        reload_result = commands.run(["systemctl", "--user", "daemon-reload"], timeout=15)
        if not reload_result["ok"]:
            raise ValueError(
                "drop-in ditulis tetapi daemon-reload gagal: "
                + (reload_result["stderr"] or "").strip()[:200]
            )

        restarted = False
        if info.get("ActiveState") == "active":
            restart = commands.run(["systemctl", "--user", "restart", unit], timeout=20)
            if not restart["ok"]:
                raise ValueError(
                    "jadwal ditulis tetapi restart timer gagal: "
                    + (restart["stderr"] or "").strip()[:200]
                )
            restarted = True

    refreshed = _show(unit, ["TimersCalendar", "NextElapseUSecRealtime", "ActiveState"])
    calendar_match = _CAL_RE.search(refreshed.get("TimersCalendar", ""))
    audit.record(
        "scheduler-schedule",
        key=key,
        unit=unit,
        previous=previous,
        current=proposed["calendar"],
    )
    return {
        "key": key,
        "unit": unit,
        "label": label,
        "previous": previous,
        "calendar": calendar_match.group(1).strip() if calendar_match else proposed["calendar"],
        "proposed": proposed,
        "restarted": restarted,
        "dropin": str(path),
        "next_trigger": _epoch(refreshed.get("NextElapseUSecRealtime")),
        "active": refreshed.get("ActiveState") == "active",
    }


def set_enabled(key: str, enabled: bool, confirm: bool = False) -> dict:
    if not confirm:
        raise ValueError("perubahan status timer memerlukan konfirmasi")
    unit, _, label, _ = _unit(key)
    action = "enable" if enabled else "disable"
    result = commands.run(["systemctl", "--user", action, "--now", unit], timeout=25)
    if not result["ok"]:
        raise ValueError(
            f"gagal {action} {unit}: " + (result["stderr"] or result["stdout"] or "").strip()[:200]
        )
    info = _show(unit, ["ActiveState", "UnitFileState", "NextElapseUSecRealtime", "TimersCalendar"])
    calendar_match = _CAL_RE.search(info.get("TimersCalendar", ""))
    audit.record("scheduler-toggle", key=key, unit=unit, enabled=enabled)
    return {
        "key": key,
        "unit": unit,
        "label": label,
        "active": info.get("ActiveState") == "active",
        "enabled": info.get("UnitFileState") == "enabled",
        "enabled_state": info.get("UnitFileState") or "unknown",
        "schedule": calendar_match.group(1).strip() if calendar_match else None,
        "next_trigger": _epoch(info.get("NextElapseUSecRealtime")),
    }


def snapshot() -> dict:
    now = int(datetime.now(timezone.utc).timestamp())
    timers = []
    for unit, service, label, key in UNITS:
        info = _show(
            unit,
            [
                "Description",
                "ActiveState",
                "UnitFileState",
                "NextElapseUSecRealtime",
                "LastTriggerUSec",
                "TimersCalendar",
                "Persistent",
                "DropInPaths",
            ],
        )
        svc = _show(
            service,
            ["ActiveState", "Result", "ExecMainStatus", "ExecMainExitTimestamp"],
        )
        calendar_match = _CAL_RE.search(info.get("TimersCalendar", ""))
        next_ts = _epoch(info.get("NextElapseUSecRealtime"))
        last_ts = _epoch(info.get("LastTriggerUSec"))
        schedule = calendar_match.group(1).strip() if calendar_match else None
        dropin = _dropin_path(unit)

        timers.append(
            {
                "key": key,
                "unit": unit,
                "service": service,
                "label": label,
                "description": info.get("Description", ""),
                "active": info.get("ActiveState") == "active",
                "active_state": info.get("ActiveState") or "unknown",
                "enabled": info.get("UnitFileState") == "enabled",
                "enabled_state": info.get("UnitFileState") or "unknown",
                "persistent": info.get("Persistent") == "yes",
                "schedule": schedule,
                "parsed": _parse_calendar(schedule),
                "last_trigger": last_ts,
                "last_trigger_iso": datetime.fromtimestamp(last_ts, tz=timezone.utc).isoformat() if last_ts else None,
                "next_trigger": next_ts,
                "next_trigger_iso": datetime.fromtimestamp(next_ts, tz=timezone.utc).isoformat() if next_ts else None,
                "next_trigger_in": (next_ts - now) if next_ts else None,
                "service_state": svc.get("ActiveState") or "unknown",
                "last_result": svc.get("Result") or None,
                "last_exit_status": svc.get("ExecMainStatus") or None,
                "last_run_iso": (
                    datetime.fromtimestamp(int(svc["ExecMainExitTimestamp"]), tz=timezone.utc).isoformat()
                    if svc.get("ExecMainExitTimestamp", "").isdigit()
                    else None
                ),
                "editable": True,
                "has_override": dropin.is_file(),
                "override_path": str(dropin),
            }
        )

    return {
        "timers": timers,
        "now": now,
        "available": any(timer["active_state"] != "unknown" for timer in timers),
        "editable": True,
        "allowed_units": [item[0] for item in UNITS],
        "timezone": config_value("general", "timezone", "Asia/Jakarta"),
        "settings": {"poll_ms": get_settings().poll_ms},
    }
