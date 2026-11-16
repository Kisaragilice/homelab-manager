"""Append-only audit log for dashboard-initiated maintenance changes.

Only non-secret metadata is recorded (action, target, result).  File contents
and environment values are never written here.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from ..config import AUDIT_LOG

MAX_BYTES = 2 * 1024 * 1024


def record(action: str, **fields: object) -> None:
    entry = {"at": datetime.now(timezone.utc).isoformat(), "action": action, **fields}
    try:
        AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
        if AUDIT_LOG.exists() and AUDIT_LOG.stat().st_size > MAX_BYTES:
            # Keep the audit log bounded without losing the most recent entries.
            text = AUDIT_LOG.read_text(encoding="utf-8", errors="replace")
            AUDIT_LOG.write_text(text[-MAX_BYTES // 2 :], encoding="utf-8")
        with AUDIT_LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        AUDIT_LOG.chmod(0o600)
    except OSError:
        # Auditing must never break the operation itself.
        pass


def recent(limit: int = 50) -> list[dict]:
    try:
        lines = AUDIT_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    items: list[dict] = []
    for line in reversed(lines[-limit * 2 :]):
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            items.append(item)
        if len(items) >= limit:
            break
    return items
