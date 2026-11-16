#!/usr/bin/env python3
"""Utilitas bersama untuk Homelab Maintenance Manager.

Semua fungsi di sini bersifat read-only terhadap project Docker, kecuali
penulisan state/log/backup di dalam /home/server/homelab-manager.
Tidak pernah mencetak token/secret ke stdout, log, atau Telegram.
"""

from __future__ import annotations

import configparser
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

MANAGER_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = MANAGER_ROOT / "config" / "manager.conf"

BULAN_ID = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]


# --------------------------------------------------------------------------
# Konfigurasi
# --------------------------------------------------------------------------
def load_config(path: str | Path | None = None) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser()
    cfg.read(path or DEFAULT_CONFIG, encoding="utf-8")
    return cfg


def root_path(cfg: configparser.ConfigParser, value: str) -> Path:
    p = Path(os.path.expanduser(value))
    return p if p.is_absolute() else MANAGER_ROOT / p


def timezone(cfg: configparser.ConfigParser) -> ZoneInfo:
    return ZoneInfo(cfg.get("general", "timezone", fallback="Asia/Jakarta"))


def now(cfg: configparser.ConfigParser) -> datetime:
    return datetime.now(timezone(cfg))


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def fmt_wib(dt: datetime | None, cfg: configparser.ConfigParser) -> str:
    if dt is None:
        return "belum pernah"
    dt = dt.astimezone(timezone(cfg))
    return f"{dt.day} {BULAN_ID[dt.month - 1]} {dt.year}, {dt:%H:%M} {dt.tzname() or 'WIB'}"


# --------------------------------------------------------------------------
# Logging (tanpa secret)
# --------------------------------------------------------------------------
def log(cfg: configparser.ConfigParser, message: str) -> None:
    stamp = now(cfg).strftime("%Y-%m-%d %H:%M:%S %Z")
    path = root_path(cfg, cfg.get("general", "log_file", fallback="logs/manager.log"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"[{stamp}] {message}\n")
    print(message, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------
# State JSON
# --------------------------------------------------------------------------
def state_path(cfg: configparser.ConfigParser) -> Path:
    return root_path(cfg, cfg.get("general", "state_file", fallback="state/state.json"))


def load_state(cfg: configparser.ConfigParser) -> dict:
    path = state_path(cfg)
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(cfg: configparser.ConfigParser, state: dict) -> None:
    path = state_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def fingerprint(data) -> str:
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


# --------------------------------------------------------------------------
# Telegram
# --------------------------------------------------------------------------
class TelegramError(RuntimeError):
    pass


def telegram_config(cfg: configparser.ConfigParser) -> tuple[str, str, bool]:
    rel = cfg.get("telegram", "env_file", fallback="config/telegram.env")
    path = root_path(cfg, rel)
    if not path.exists():
        raise TelegramError(f"file konfigurasi Telegram belum ada: {path}")
    values: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                values[key.strip()] = val.strip().strip("'\"")
    except OSError as exc:
        raise TelegramError(f"tidak dapat membaca konfigurasi Telegram: {exc}") from exc

    token = values.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = values.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        raise TelegramError("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID belum diisi")
    silent = values.get("TELEGRAM_SILENT", "false").lower() in {"1", "true", "yes"}
    return token, chat_id, silent


def _sanitize(text: str, token: str) -> str:
    if token:
        text = text.replace(token, "<token-disembunyikan>")
    return text[:500]


def send_telegram(cfg: configparser.ConfigParser, text: str, *, silent: bool = False) -> None:
    token, chat_id, conf_silent = telegram_config(cfg)
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode(
        {
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": "true",
            "disable_notification": "true" if (silent or conf_silent) else "false",
        }
    ).encode()
    req = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = json.load(resp)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            pass
        raise TelegramError(f" Telegram HTTP {exc.code}: {_sanitize(detail, token)}") from None
    except Exception as exc:  # noqa: BLE001
        raise TelegramError(f" Telegram tidak dapat dihubungi: {_sanitize(str(exc), token)}") from None

    if not body.get("ok"):
        raise TelegramError(f" Telegram menolak pesan: {_sanitize(str(body), token)}")


def should_notify(
    cfg: configparser.ConfigParser,
    state: dict,
    key: str,
    fp: str,
    *,
    repeat_hours: int | None = None,
) -> bool:
    """Dedupe notifikasi: fingerprint sama tidak dikirim berulang."""
    if repeat_hours is None:
        repeat_hours = cfg.getint("notify", "repeat_hours", fallback=24)
    entry = state.setdefault("notifications", {}).get(key)
    if not entry or entry.get("fingerprint") != fp:
        return True
    if repeat_hours <= 0:
        return False
    last = parse_iso(entry.get("at"))
    if last is None:
        return True
    return now(cfg) - last.astimezone(now(cfg).tzinfo) >= timedelta(hours=repeat_hours)


def mark_notified(cfg: configparser.ConfigParser, state: dict, key: str, fp: str) -> None:
    state.setdefault("notifications", {})[key] = {
        "fingerprint": fp,
        "at": iso(now(cfg)),
    }


def notify_or_log(
    cfg: configparser.ConfigParser,
    state: dict,
    key: str,
    text: str,
    fp: str,
    *,
    repeat_hours: int | None = None,
    silent: bool = False,
) -> bool:
    """Kirim notifikasi bila perlu; catat kegagalan Telegram di state."""
    if not should_notify(cfg, state, key, fp, repeat_hours=repeat_hours):
        log(cfg, f"notifikasi '{key}' dilewati (fingerprint sama, masih dalam jeda)")
        return False
    try:
        send_telegram(cfg, text, silent=silent)
        mark_notified(cfg, state, key, fp)
        log(cfg, f"notifikasi '{key}' terkirim ke Telegram")
        return True
    except TelegramError as exc:
        state.setdefault("telegram_errors", []).append(
            {"at": iso(now(cfg)), "key": key, "error": str(exc)}
        )
        state["telegram_errors"] = state["telegram_errors"][-10:]
        log(cfg, f"notifikasi '{key}' GAGAL: {exc}")
        return False


# --------------------------------------------------------------------------
# Helper sistem (read-only)
# --------------------------------------------------------------------------
def run(cmd: list[str], *, timeout: int = 60, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        env={**os.environ, **(env or {})},
    )


def human_size(num_bytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num_bytes < 1024 or unit == "TB":
            return f"{num_bytes:.1f} {unit}" if unit != "B" else f"{int(num_bytes)} B"
        num_bytes /= 1024
    return f"{num_bytes:.1f} TB"


def uptime_text() -> str:
    try:
        secs = float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError):
        return "tidak diketahui"
    days, rem = divmod(int(secs), 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    parts = []
    if days:
        parts.append(f"{days} hari")
    if hours:
        parts.append(f"{hours} jam")
    parts.append(f"{minutes} menit")
    return " ".join(parts)


def memory_text() -> str:
    info: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, _, val = line.partition(":")
            info[key] = int(val.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        return "tidak diketahui"
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", 0)
    used = total - avail
    pct = (used / total * 100) if total else 0
    return f"{human_size(used)} / {human_size(total)} ({pct:.0f}%)"


def disk_text(path: str = "/") -> str:
    st = os.statvfs(path)
    total = st.f_blocks * st.f_frsize
    free = st.f_bavail * st.f_frsize
    used = total - st.f_bfree * st.f_frsize
    pct = (used / (used + free) * 100) if (used + free) else 0
    return f"{human_size(used)} / {human_size(total)} ({pct:.0f}%), bebas {human_size(free)}"


def disk_free_bytes(path: str = "/") -> int:
    st = os.statvfs(path)
    return st.f_bavail * st.f_frsize


def docker_containers() -> list[dict]:
    """Daftar container (semua status) via docker ps, tanpa menyentuh state container."""
    try:
        proc = run(["docker", "ps", "-a", "--format", "{{json .}}"], timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    rows = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        labels = {}
        for item in (row.get("Labels") or "").split(","):
            if "=" in item:
                k, _, v = item.partition("=")
                labels[k] = v
        row["label_map"] = labels
        row["project"] = labels.get("com.docker.compose.project", "")
        row["service"] = labels.get("com.docker.compose.service", "")
        rows.append(row)
    return rows


def docker_image_digests(image: str) -> list[str]:
    try:
        proc = run(
            ["docker", "image", "inspect", image, "-f", "{{range .RepoDigests}}{{.}}\n{{end}}"],
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    return [ln.strip() for ln in proc.stdout.splitlines() if "@" in ln]


def docker_image_id(image: str) -> str | None:
    try:
        proc = run(["docker", "image", "inspect", image, "-f", "{{.Id}}"], timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    value = proc.stdout.strip()
    return value or None


def is_image_id(ref: str) -> bool:
    name = ref.split("@", 1)[0]
    if ":" in name.rsplit("/", 1)[-1]:
        return False
    parts = ref.split(":")
    candidate = parts[-1] if len(parts) > 1 else ref
    return candidate.startswith("sha256:") or (
        len(candidate) in (12, 64) and all(c in "0123456789abcdef" for c in candidate)
    )


class FileLock:
    """flock sederhana agar pemeriksaan/backup tidak tumpang tindih."""

    def __init__(self, cfg: configparser.ConfigParser, name: str):
        self.path = root_path(cfg, f"state/{name}.lock")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = None

    def __enter__(self):
        self._fh = open(self.path, "w", encoding="utf-8")
        try:
            fcntl.flock(self._fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._fh.close()
            self._fh = None
            raise RuntimeError("proses lain sedang berjalan") from None
        return self

    def __exit__(self, *exc):
        if self._fh:
            fcntl.flock(self._fh, fcntl.LOCK_UN)
            self._fh.close()


def temp_dir(prefix: str) -> str:
    base = Path("/tmp/opencode")
    base.mkdir(parents=True, exist_ok=True)
    return tempfile.mkdtemp(prefix=prefix, dir=str(base))
