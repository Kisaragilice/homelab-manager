"""Host statistics read directly from /proc and the filesystem."""

from __future__ import annotations

import os
import shutil
import socket
import threading
import time
from datetime import datetime, timezone

from . import commands

_cpu_lock = threading.Lock()
_cpu_cache: dict = {"at": 0.0, "value": None}


def cpu_percent() -> float | None:
    """CPU utilisation from a short /proc/stat delta (cached ~2 s)."""
    now = time.time()
    with _cpu_lock:
        if _cpu_cache["value"] is not None and now - _cpu_cache["at"] < 2.0:
            return _cpu_cache["value"]
    try:
        with open("/proc/stat", "r", encoding="utf-8") as handle:
            first = [int(v) for v in handle.readline().split()[1:]]
        time.sleep(0.2)
        with open("/proc/stat", "r", encoding="utf-8") as handle:
            second = [int(v) for v in handle.readline().split()[1:]]
    except (OSError, ValueError):
        return None

    idle_a = first[3] + (first[4] if len(first) > 4 else 0)
    idle_b = second[3] + (second[4] if len(second) > 4 else 0)
    total_a, total_b = sum(first), sum(second)
    d_total = total_b - total_a
    if d_total <= 0:
        return None
    value = round(max(0.0, min(100.0, 100.0 * (d_total - (idle_b - idle_a)) / d_total)), 1)
    with _cpu_lock:
        _cpu_cache["at"] = time.time()
        _cpu_cache["value"] = value
    return value


def _memory() -> dict:
    info: dict[str, int] = {}
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as handle:
            for line in handle:
                key, _, rest = line.partition(":")
                try:
                    info[key] = int(rest.strip().split()[0]) * 1024
                except (IndexError, ValueError):
                    continue
    except OSError:
        return {"total": None, "used": None, "available": None, "percent": None}
    total = info.get("MemTotal")
    available = info.get("MemAvailable")
    if not total:
        return {"total": None, "used": None, "available": None, "percent": None}
    used = total - (available if available is not None else info.get("MemFree", 0))
    return {
        "total": total,
        "used": used,
        "available": available,
        "percent": round(100.0 * used / total, 1),
        "swap_total": info.get("SwapTotal"),
        "swap_used": (info.get("SwapTotal", 0) - info.get("SwapFree", 0)) or None,
    }


def _disk() -> dict:
    try:
        usage = shutil.disk_usage("/")
    except OSError:
        return {"total": None, "used": None, "free": None, "percent": None}
    return {
        "total": usage.total,
        "used": usage.used,
        "free": usage.free,
        "percent": round(100.0 * usage.used / usage.total, 1) if usage.total else None,
    }


def _os_release() -> dict:
    data: dict[str, str] = {}
    try:
        with open("/etc/os-release", "r", encoding="utf-8") as handle:
            for line in handle:
                key, _, value = line.strip().partition("=")
                data[key] = value.strip().strip('"')
    except OSError:
        pass
    return {
        "name": data.get("PRETTY_NAME") or data.get("NAME") or "Unknown",
        "id": data.get("ID"),
        "version": data.get("VERSION_ID"),
    }


def _normalize_kernel(version: str) -> str:
    # package: 7.3.4.arch1-1  ->  running style: 7.3.4-arch1-1
    return version.replace(".arch", "-arch")


def _installed_kernel() -> str | None:
    result = commands.run(["pacman", "-Q", "linux"], timeout=8)
    if not result["ok"]:
        return None
    parts = result["stdout"].split()
    return parts[1] if len(parts) >= 2 else None


def _uptime() -> tuple[int | None, str | None]:
    try:
        with open("/proc/uptime", "r", encoding="utf-8") as handle:
            seconds = int(float(handle.readline().split()[0]))
    except (OSError, ValueError, IndexError):
        return None, None
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        text = f"{days} hari {hours} jam"
    elif hours:
        text = f"{hours} jam {minutes} menit"
    else:
        text = f"{minutes} menit"
    return seconds, text


def _boot_time() -> str | None:
    try:
        with open("/proc/stat", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("btime "):
                    ts = int(line.split()[1])
                    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    except (OSError, ValueError, IndexError):
        pass
    return None


def snapshot() -> dict:
    running_kernel = os.uname().release
    installed_kernel = _installed_kernel()
    reboot_required = None
    if installed_kernel:
        reboot_required = _normalize_kernel(installed_kernel) != running_kernel

    try:
        load1, load5, load15 = os.getloadavg()
    except OSError:
        load1 = load5 = load15 = None

    uptime_seconds, uptime_human = _uptime()

    return {
        "hostname": socket.gethostname(),
        "os": _os_release(),
        "kernel": {
            "running": running_kernel,
            "installed": installed_kernel,
            "reboot_required": reboot_required,
        },
        "cpu": {
            "percent": cpu_percent(),
            "cores": os.cpu_count(),
            "load": {"1m": load1, "5m": load5, "15m": load15},
        },
        "memory": _memory(),
        "disk": _disk(),
        "uptime": {"seconds": uptime_seconds, "human": uptime_human, "boot_time": _boot_time()},
        "collected_at": datetime.now(timezone.utc).isoformat(),
    }
