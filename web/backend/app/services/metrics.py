"""Lightweight CPU / RAM history sampler (stdlib only).

Samples are written to a local SQLite database every ``HM_WEB_METRICS_INTERVAL``
seconds and pruned after ``HM_WEB_METRICS_RETENTION_DAYS`` days.  No external
dependency (psutil) is required; values come straight from ``/proc``.
"""

from __future__ import annotations

import pathlib
import sqlite3
import threading
import time

RANGES = {
    "1h": (3600, 30),
    "6h": (6 * 3600, 120),
    "24h": (24 * 3600, 300),
}


def _read_cpu_times() -> tuple[int, int]:
    with open("/proc/stat", "r", encoding="utf-8") as handle:
        fields = handle.readline().split()
    values = [int(v) for v in fields[1:]]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    return idle, sum(values)


def _read_mem() -> tuple[int, int]:
    info: dict[str, int] = {}
    with open("/proc/meminfo", "r", encoding="utf-8") as handle:
        for line in handle:
            key, _, rest = line.partition(":")
            try:
                info[key] = int(rest.strip().split()[0]) * 1024
            except (IndexError, ValueError):
                continue
    total = info.get("MemTotal", 0)
    available = info.get("MemAvailable", info.get("MemFree", 0))
    return max(total - available, 0), total


class MetricsStore:
    def __init__(self, path: pathlib.Path, interval: int, retention_days: int) -> None:
        self.path = path
        self.interval = interval
        self.retention_seconds = retention_days * 86400
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_cpu: tuple[int, int] | None = None
        self._last_prune = 0.0

    # -- setup ---------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=5)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def init_db(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS samples (
                    ts        INTEGER PRIMARY KEY,
                    cpu       REAL NOT NULL,
                    mem_used  INTEGER NOT NULL,
                    mem_total INTEGER NOT NULL
                )
                """
            )

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.init_db()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="metrics-sampler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    # -- sampling ------------------------------------------------------
    def _loop(self) -> None:
        # Prime the CPU counters so the first stored point is meaningful.
        try:
            first = _read_cpu_times()
            time.sleep(0.5)
            self._last_cpu = first
        except OSError:
            self._last_cpu = None

        while not self._stop.is_set():
            try:
                self._sample_once()
            except (OSError, sqlite3.Error):
                pass
            self._stop.wait(self.interval)

    def _sample_once(self) -> None:
        now = int(time.time())
        cpu_pct: float | None = None
        try:
            idle, total = _read_cpu_times()
            if self._last_cpu:
                d_idle = idle - self._last_cpu[0]
                d_total = total - self._last_cpu[1]
                if d_total > 0:
                    cpu_pct = round(max(0.0, min(100.0, 100.0 * (d_total - d_idle) / d_total)), 2)
            self._last_cpu = (idle, total)
        except OSError:
            pass

        try:
            used, total_mem = _read_mem()
        except OSError:
            return
        if cpu_pct is None or total_mem <= 0:
            return

        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO samples (ts, cpu, mem_used, mem_total) VALUES (?, ?, ?, ?)",
                (now, cpu_pct, used, total_mem),
            )
            if now - self._last_prune > 3600:
                conn.execute(
                    "DELETE FROM samples WHERE ts < ?", (now - self.retention_seconds,)
                )
                self._last_prune = now

    # -- querying ------------------------------------------------------
    def latest(self) -> dict | None:
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT ts, cpu, mem_used, mem_total FROM samples ORDER BY ts DESC LIMIT 1"
                ).fetchone()
        except sqlite3.Error:
            return None
        if not row:
            return None
        ts, cpu, used, total = row
        return {
            "ts": ts,
            "cpu": cpu,
            "mem": round(100.0 * used / total, 2) if total else None,
            "mem_used": used,
            "mem_total": total,
        }

    def series(self, range_key: str) -> dict:
        span, bucket = RANGES.get(range_key, RANGES["1h"])
        now = int(time.time())
        since = now - span
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT (ts / ?) * ? AS b,
                           AVG(cpu),
                           AVG(mem_used),
                           AVG(mem_total),
                           COUNT(*)
                    FROM samples
                    WHERE ts >= ?
                    GROUP BY b
                    ORDER BY b
                    """,
                    (bucket, bucket, since),
                ).fetchall()
        except sqlite3.Error:
            rows = []

        points = []
        for b, cpu, used, total, count in rows:
            total = total or 0
            points.append(
                {
                    "t": int(b),
                    "cpu": round(float(cpu), 2),
                    "mem": round(100.0 * used / total, 2) if total else None,
                    "mem_used": int(used),
                    "mem_total": int(total),
                    "samples": count,
                }
            )

        available = bool(points)
        return {
            "range": range_key if range_key in RANGES else "1h",
            "bucket_seconds": bucket,
            "interval_seconds": self.interval,
            "retention_days": round(self.retention_seconds / 86400, 1),
            "available": available,
            "reason": None if available else "no samples collected yet",
            "points": points,
        }
