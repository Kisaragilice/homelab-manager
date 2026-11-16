"""Allow-listed execution of existing maintenance commands.

Only the three commands below can ever run.  The argument vectors are fixed in
this module, ``shell=False`` is used and no request data reaches argv.
Actions are serialised: at most one maintenance command runs at a time, so
concurrent writes to ``state/state.json`` are impossible.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone

from ..config import DISPATCHER, PROJECT_ROOT, get_settings
from . import commands

MAX_LINES = 400
KEEP_JOBS = 30

ACTIONS = {
    "check-arch": {
        "label": "Check Arch updates",
        "steps": [[str(DISPATCHER), "check", "arch"]],
        "timeout": "check",
    },
    "check-docker": {
        "label": "Check Docker updates",
        "steps": [[str(DISPATCHER), "check", "docker"]],
        "timeout": "check",
    },
    "check-all": {
        "label": "Check Arch + Docker updates",
        "steps": [
            [str(DISPATCHER), "check", "arch"],
            [str(DISPATCHER), "check", "docker"],
        ],
        "timeout": "check",
    },
    "backup": {
        "label": "Run backup",
        "steps": [[str(DISPATCHER), "backup"]],
        "timeout": "backup",
    },
}

_lock = threading.Lock()
_jobs: dict[str, dict] = {}
_order: deque[str] = deque()
_active: str | None = None
_last_started: dict[str, float] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _public(job: dict, full: bool = False) -> dict:
    lines = list(job["lines"])
    if not full:
        lines = lines[-200:]
    return {
        "id": job["id"],
        "kind": job["kind"],
        "label": job["label"],
        "status": job["status"],
        "created_at": job["created_at"],
        "started_at": job["started_at"],
        "finished_at": job["finished_at"],
        "exit_code": job["exit_code"],
        "error": job["error"],
        "command": job["display"],
        "output": lines,
        "truncated": job["dropped"] > 0,
        "duration_seconds": job["duration"],
    }


def _append(job: dict, line: str) -> None:
    if len(job["lines"]) >= MAX_LINES:
        job["lines"].popleft()
        job["dropped"] += 1
    job["lines"].append(line.rstrip("\n"))


def _execute(job: dict, steps: list[list[str]], timeout: int) -> None:
    global _active
    proc: subprocess.Popen | None = None
    try:
        with _lock:
            job["status"] = "running"
            job["started_at"] = _now_iso()
            job["started_monotonic"] = time.monotonic()

        exit_code = 0
        for argv in steps:
            _append(job, "$ " + " ".join(argv))
            started = time.monotonic()
            proc = subprocess.Popen(
                argv,
                cwd=str(PROJECT_ROOT),
                env=commands.base_env(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                start_new_session=True,
            )
            deadline = started + timeout
            if proc.stdout is not None:
                for line in proc.stdout:
                    _append(job, line)
                    if time.monotonic() > deadline:
                        break
            try:
                remaining = max(1.0, deadline - time.monotonic())
                exit_code = proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                _append(job, f"!! command exceeded {timeout}s timeout — terminated")
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait(timeout=10)
                except (ProcessLookupError, subprocess.TimeoutExpired, PermissionError):
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
                exit_code = 124
            if exit_code != 0:
                break

        with _lock:
            job["exit_code"] = exit_code
            job["status"] = "success" if exit_code == 0 else ("timeout" if exit_code == 124 else "failed")
            if job["status"] == "failed":
                job["error"] = f"command exited with status {exit_code}"
    except FileNotFoundError:
        with _lock:
            job["status"] = "failed"
            job["error"] = "dispatcher executable not found"
    except Exception as exc:  # noqa: BLE001 - job must never crash the server
        with _lock:
            job["status"] = "failed"
            job["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        with _lock:
            job["finished_at"] = _now_iso()
            job["duration"] = round(time.monotonic() - job["started_monotonic"], 1)
            _active = None
        if proc and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass


def _execute_custom(job: dict, func, timeout: int) -> None:
    """Run a dashboard-internal job (restore) under the shared job lock."""
    global _active
    try:
        with _lock:
            job["status"] = "running"
            job["started_at"] = _now_iso()
            job["started_monotonic"] = time.monotonic()

        def emit(line: str) -> None:
            _append(job, line)

        ok, error = func(job, emit, timeout)
        with _lock:
            job["exit_code"] = 0 if ok else 1
            job["status"] = "success" if ok else "failed"
            job["error"] = None if ok else (error or "restore gagal — lihat output")
    except Exception as exc:  # noqa: BLE001 - job must never crash the server
        with _lock:
            job["status"] = "failed"
            job["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        with _lock:
            job["finished_at"] = _now_iso()
            job["duration"] = round(time.monotonic() - job["started_monotonic"], 1)
            _active = None


def start_custom(
    kind: str,
    label: str,
    display: str,
    func,
    timeout: int,
) -> tuple[dict | None, int, str | None]:
    """Register and run a non-argv job using the shared runner serialisation."""
    global _active
    with _lock:
        if _active is not None:
            return None, 409, f"another action is still running ({_active})"
        job_id = uuid.uuid4().hex[:12]
        job = {
            "id": job_id,
            "kind": kind,
            "label": label,
            "status": "queued",
            "created_at": _now_iso(),
            "started_at": None,
            "finished_at": None,
            "started_monotonic": time.monotonic(),
            "duration": None,
            "exit_code": None,
            "error": None,
            "lines": deque(maxlen=MAX_LINES),
            "dropped": 0,
            "display": display,
        }
        _jobs[job_id] = job
        _order.append(job_id)
        while len(_order) > KEEP_JOBS:
            old = _order.popleft()
            if old != _active:
                _jobs.pop(old, None)
        _active = kind
        _last_started[kind] = time.time()
        public = _public(job)

    thread = threading.Thread(target=_execute_custom, args=(job, func, timeout), daemon=True)
    thread.start()
    return public, 202, None


def start(kind: str, confirmed: bool = False) -> tuple[dict | None, int, str | None]:
    """Start an allowed action. Returns (job, http_status, error)."""
    global _active
    spec = ACTIONS.get(kind)
    if not spec:
        return None, 404, "unknown action"

    settings = get_settings()
    timeout = getattr(settings, f"command_timeout_{spec['timeout']}")

    if kind == "backup" and not confirmed:
        return None, 400, "backup requires explicit confirmation"

    with _lock:
        if _active is not None:
            return None, 409, f"another action is still running ({_active})"
        last = _last_started.get(kind, 0)
        cooldown = settings.action_cooldown_seconds
        if cooldown and time.time() - last < cooldown:
            wait = int(cooldown - (time.time() - last))
            return None, 429, f"please wait {wait}s before running this action again"

        job_id = uuid.uuid4().hex[:12]
        job = {
            "id": job_id,
            "kind": kind,
            "label": spec["label"],
            "status": "queued",
            "created_at": _now_iso(),
            "started_at": None,
            "finished_at": None,
            "started_monotonic": time.monotonic(),
            "duration": None,
            "exit_code": None,
            "error": None,
            "lines": deque(maxlen=MAX_LINES),
            "dropped": 0,
            "display": " ; ".join(" ".join(step) for step in spec["steps"]),
        }
        _jobs[job_id] = job
        _order.append(job_id)
        while len(_order) > KEEP_JOBS:
            old = _order.popleft()
            if old != _active:
                _jobs.pop(old, None)
        _active = kind
        _last_started[kind] = time.time()

    thread = threading.Thread(target=_execute, args=(job, spec["steps"], timeout), daemon=True)
    thread.start()
    with _lock:
        return _public(job), 202, None


def get(job_id: str) -> dict | None:
    with _lock:
        job = _jobs.get(job_id)
        return _public(job) if job else None


def list_jobs() -> dict:
    with _lock:
        jobs = [_public(_jobs[job_id]) for job_id in reversed(_order) if job_id in _jobs]
        active = _active
    return {"jobs": jobs, "active": active, "count": len(jobs)}
