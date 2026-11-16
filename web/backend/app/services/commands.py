"""Small subprocess helpers.

Every command executed by the dashboard is an explicit argument list defined
in this codebase.  ``shell=False`` is always used and no user input is ever
placed into an argument vector.
"""

from __future__ import annotations

import os
import pathlib
import subprocess
from typing import Sequence

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[3]


def base_env() -> dict[str, str]:
    """Minimal, predictable environment for child processes."""
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": os.environ.get("HOME", "/home/server"),
        "USER": os.environ.get("USER", "server"),
        "LOGNAME": os.environ.get("LOGNAME", "server"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime_dir:
        uid = os.getuid()
        candidate = f"/run/user/{uid}"
        if os.path.isdir(candidate):
            runtime_dir = candidate
    if runtime_dir:
        env["XDG_RUNTIME_DIR"] = runtime_dir
    return env


def run(
    argv: Sequence[str],
    timeout: float = 15,
    cwd: pathlib.Path | str | None = None,
) -> dict:
    """Run a fixed argument list and capture its output."""
    if not isinstance(argv, (list, tuple)) or not argv:
        raise ValueError("argv must be a non-empty argument list")
    if not all(isinstance(part, str) for part in argv):
        raise ValueError("argv must contain only strings")

    try:
        proc = subprocess.run(
            list(argv),
            cwd=str(cwd) if cwd else None,
            env=base_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return {"ok": False, "code": None, "stdout": "", "stderr": "executable not found", "timed_out": False}
    except subprocess.TimeoutExpired:
        return {"ok": False, "code": None, "stdout": "", "stderr": "command timed out", "timed_out": True}
    except OSError as exc:  # pragma: no cover - defensive
        return {"ok": False, "code": None, "stdout": "", "stderr": str(exc), "timed_out": False}

    return {
        "ok": proc.returncode == 0,
        "code": proc.returncode,
        "stdout": proc.stdout or "",
        "stderr": proc.stderr or "",
        "timed_out": False,
    }
