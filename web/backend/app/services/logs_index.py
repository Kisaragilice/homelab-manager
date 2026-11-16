"""Parser for the single permitted log source: ``logs/manager.log``."""

from __future__ import annotations

import re
import threading
from datetime import datetime, timedelta, timezone

from ..config import LOG_FILE

_lock = threading.Lock()
_cache: dict = {"key": None, "entries": None}

_LINE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})(?: ([A-Z]{2,5}))?\]\s*(.*)$")

CATEGORIES = ("arch", "docker", "backup", "report", "telegram", "system")
LEVELS = ("info", "warn", "error")

_TZ = timezone(timedelta(hours=7))  # manager.log always writes WIB


def _classify(message: str) -> tuple[str, str]:
    text = message.lower()
    if "gagal" in text or "traceback" in text or "error" in text or "failed" in text:
        level = "error"
    elif (
        "dilewati" in text
        or "catatan" in text
        or "peringatan" in text
        or "tidak ditemukan" in text
        or "warn" in text
    ):
        level = "warn"
    else:
        level = "info"

    if "notifikasi" in text or "telegram" in text:
        # Notification lines are grouped by the subject of the notification so
        # "notifikasi 'backup-success'" still lands in the backup view.
        key_match = re.search(r"notifikasi '([a-z0-9]+)", text)
        if key_match:
            subject = key_match.group(1)
            if subject in ("arch", "docker", "backup", "report"):
                category = subject
            else:
                category = "telegram"
        else:
            category = "telegram"
    elif "backup" in text:
        category = "backup"
    elif "docker" in text:
        category = "docker"
    elif "arch" in text or "aur" in text:
        category = "arch"
    elif "report" in text or "laporan" in text:
        category = "report"
    else:
        category = "system"
    return category, level


def _parse(text: str) -> list[dict]:
    entries: list[dict] = []
    for raw in text.splitlines():
        line = raw.rstrip("\n")
        if not line:
            continue
        match = _LINE_RE.match(line)
        if not match:
            if entries:
                entries[-1]["message"] += "\n" + line
            continue
        stamp, tzname, message = match.groups()
        try:
            local = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").replace(tzinfo=_TZ)
        except ValueError:
            continue
        category, level = _classify(message)
        entries.append(
            {
                "timestamp": local.isoformat(),
                "time": stamp,
                "tz": tzname or "WIB",
                "level": level,
                "category": category,
                "message": message,
            }
        )
    return entries


def _load() -> tuple[list[dict] | None, str | None]:
    try:
        stat = LOG_FILE.stat()
    except OSError:
        return None, "log file not found"
    key = (stat.st_mtime_ns, stat.st_size)
    with _lock:
        if _cache["key"] == key:
            return _cache["entries"], None
    try:
        if stat.st_size > 5 * 1024 * 1024:
            with LOG_FILE.open("rb") as handle:
                handle.seek(-5 * 1024 * 1024, 2)
                text = handle.read().decode("utf-8", errors="replace")
            text = text.split("\n", 1)[-1]  # drop partial first line
        else:
            text = LOG_FILE.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return None, str(exc)
    entries = _parse(text)
    with _lock:
        _cache["key"] = key
        _cache["entries"] = entries
    return entries, None


def query(
    category: str | None = None,
    level: str | None = None,
    text: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    entries, error = _load()
    entries = entries or []
    filtered = entries
    if category and category in CATEGORIES:
        filtered = [item for item in filtered if item["category"] == category]
    if level and level in LEVELS:
        filtered = [item for item in filtered if item["level"] == level]
    if text:
        needle = text.lower()
        filtered = [item for item in filtered if needle in item["message"].lower()]

    total = len(filtered)
    newest_first = list(reversed(filtered))
    page = newest_first[offset : offset + limit]

    counts = {name: 0 for name in CATEGORIES}
    for item in entries:
        counts[item["category"]] += 1
    level_counts = {name: 0 for name in LEVELS}
    for item in entries:
        level_counts[item["level"]] += 1

    return {
        "items": page,
        "total": total,
        "offset": offset,
        "limit": limit,
        "returned": len(page),
        "counts": counts,
        "level_counts": level_counts,
        "source": str(LOG_FILE),
        "error": error,
        "available": error is None,
    }
