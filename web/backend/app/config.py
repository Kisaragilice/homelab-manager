"""Configuration and filesystem paths.

Deployment settings come from environment variables (optionally seeded from
``web/config/web.env``).  Nothing here reads or exposes secrets.
"""

from __future__ import annotations

import configparser
import os
import pathlib
from dataclasses import dataclass
from functools import lru_cache

WEB_DIR = pathlib.Path(__file__).resolve().parents[2]
PROJECT_ROOT = WEB_DIR.parent

MANAGER_CONFIG = PROJECT_ROOT / "config" / "manager.conf"
STATE_FILE = PROJECT_ROOT / "state" / "state.json"
LOG_FILE = PROJECT_ROOT / "logs" / "manager.log"
BACKUP_ROOT = PROJECT_ROOT / "backups"
DISPATCHER = PROJECT_ROOT / "bin" / "homelab-manager"

DATA_DIR = WEB_DIR / "data"
METRICS_DB = DATA_DIR / "metrics.sqlite"
WEB_LOG_DIR = WEB_DIR / "logs"
RESTORE_DIR = DATA_DIR / "restore"
AUDIT_LOG = DATA_DIR / "audit.log"

SYSTEMD_USER_DIR = pathlib.Path.home() / ".config" / "systemd" / "user"

ENV_FILE = WEB_DIR / "config" / "web.env"


def load_env_file(path: pathlib.Path = ENV_FILE) -> None:
    """Load KEY=VALUE lines without overriding variables already set.

    systemd's ``EnvironmentFile=`` wins because it is applied before Python
    starts; this helper only makes ``python -m app`` behave the same way.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def _env_str(name: str, default: str) -> str:
    value = os.environ.get(name)
    return default if value is None or value == "" else value


def _env_int(name: str, default: int, minimum: int | None = None) -> int:
    try:
        value = int(os.environ.get(name, default))
    except (TypeError, ValueError):
        value = default
    if minimum is not None:
        value = max(minimum, value)
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_paths(name: str, default: list[str]) -> list[pathlib.Path]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return [pathlib.Path(item) for item in default]
    paths = []
    for item in raw.split(os.pathsep):
        item = item.strip()
        if item:
            paths.append(pathlib.Path(item).expanduser())
    return paths or [pathlib.Path(item) for item in default]


def _default_backup_roots() -> list[str]:
    return [str(PROJECT_ROOT / "backups")]


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    workers: int
    log_level: str
    metrics_interval: int
    metrics_retention_days: int
    frontend_dist: pathlib.Path
    auth_token: str
    forwarded_allow_ips: str
    root_path: str
    poll_ms: int
    command_timeout_check: int
    command_timeout_backup: int
    action_cooldown_seconds: int
    upload_max_mb: int
    restore_root_prefix: pathlib.Path

    @property
    def auth_enabled(self) -> bool:
        return bool(self.auth_token)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_env_file()
    dist = pathlib.Path(
        _env_str("HM_WEB_FRONTEND_DIST", str(WEB_DIR / "frontend" / "dist"))
    ).expanduser()
    return Settings(
        host=_env_str("HM_WEB_HOST", "0.0.0.0"),
        port=_env_int("HM_WEB_PORT", 8090, 1),
        workers=_env_int("HM_WEB_WORKERS", 1, 1),
        log_level=_env_str("HM_WEB_LOG_LEVEL", "info").lower(),
        metrics_interval=_env_int("HM_WEB_METRICS_INTERVAL", 30, 5),
        metrics_retention_days=_env_int("HM_WEB_METRICS_RETENTION_DAYS", 7, 1),
        frontend_dist=dist,
        auth_token=os.environ.get("HM_WEB_AUTH_TOKEN", "").strip(),
        forwarded_allow_ips=_env_str("HM_WEB_FORWARDED_ALLOW_IPS", "127.0.0.1"),
        root_path=_env_str("HM_WEB_ROOT_PATH", "").rstrip("/"),
        poll_ms=_env_int("HM_WEB_POLL_MS", 10000, 3000),
        command_timeout_check=_env_int("HM_WEB_TIMEOUT_CHECK", 900, 60),
        command_timeout_backup=_env_int("HM_WEB_TIMEOUT_BACKUP", 3600, 60),
        action_cooldown_seconds=_env_int("HM_WEB_ACTION_COOLDOWN", 60, 0),
        upload_max_mb=_env_int("HM_WEB_UPLOAD_MAX_MB", 512, 1),
        restore_root_prefix=pathlib.Path(
            os.environ.get("HM_WEB_RESTORE_ROOT_PREFIX", "") or "/"
        ).expanduser(),
    )


def backup_roots() -> list[pathlib.Path]:
    """Allow-listed storage roots, normalised and de-duplicated.

    ``HM_WEB_BACKUP_ROOTS`` is a ``:``-separated list.  When unset only the
    project ``backups`` directory is allowed.  Absolute paths are required so
    the set cannot change with the process working directory.
    """
    result: list[pathlib.Path] = []
    seen: set[str] = set()
    for path in _env_paths("HM_WEB_BACKUP_ROOTS", _default_backup_roots()):
        candidate = path.resolve()
        if not candidate.is_absolute():
            continue
        key = str(candidate)
        if key not in seen:
            seen.add(key)
            result.append(candidate)
    return result


_manager_config_cache: tuple[float, dict] | None = None


def load_manager_config() -> dict:
    """Read the non-secret maintenance config (``config/manager.conf``)."""
    global _manager_config_cache
    try:
        mtime = MANAGER_CONFIG.stat().st_mtime
    except OSError:
        return {}
    if _manager_config_cache and _manager_config_cache[0] == mtime:
        return _manager_config_cache[1]

    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(MANAGER_CONFIG, encoding="utf-8")
    except (OSError, configparser.Error):
        return {}
    data = {section: dict(parser.items(section)) for section in parser.sections()}
    _manager_config_cache = (mtime, data)
    return data


def config_value(section: str, key: str, default: str = "") -> str:
    return load_manager_config().get(section, {}).get(key, default)


def resolve_manager_path(value: str) -> pathlib.Path:
    """Mirror ``scripts/lib/common.root_path`` for manager.conf paths."""
    path = pathlib.Path(os.path.expanduser(value))
    return path if path.is_absolute() else PROJECT_ROOT / path


def active_backup_root() -> pathlib.Path:
    """The backup root the maintenance engine currently uses."""
    value = config_value("backup", "backup_root", "backups") or "backups"
    return resolve_manager_path(value).resolve()


def allowed_backup_root(path: pathlib.Path) -> bool:
    """True when *path* is one of the configured allow-listed roots."""
    try:
        target = path.resolve()
    except OSError:
        return False
    for root in backup_roots():
        try:
            target.relative_to(root)
        except ValueError:
            continue
        return True
    return False


def write_manager_values(section: str, updates: dict[str, str]) -> None:
    """Rewrite individual keys in ``manager.conf`` without losing comments.

    The file is edited line by line so comments, ordering and unrelated keys
    are preserved.  Writes are atomic and keep the original file mode.
    """
    path = MANAGER_CONFIG
    try:
        original = path.read_text(encoding="utf-8")
        mode = path.stat().st_mode & 0o777
    except OSError as exc:
        raise OSError(f"manager.conf tidak dapat dibaca: {exc}") from exc

    lines = original.splitlines(keepends=True)
    header = f"[{section}]"
    section_start = None
    section_end = len(lines)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped == header:
            section_start = index
            continue
        if section_start is not None and stripped.startswith("[") and stripped.endswith("]"):
            section_end = index
            break

    if section_start is None:
        raise ValueError(f"section [{section}] tidak ditemukan di manager.conf")

    remaining = dict(updates)
    new_lines: list[str] = []
    for index, line in enumerate(lines):
        if section_start < index < section_end:
            stripped = line.strip()
            key = stripped.split("=", 1)[0].strip() if "=" in stripped else ""
            if key and key in remaining and not stripped.startswith("#"):
                new_lines.append(f"{key} = {remaining.pop(key)}\n")
                continue
        new_lines.append(line)

    if remaining:
        insert_at = section_start + 1
        while insert_at < section_end and lines[insert_at].strip() == "":
            insert_at += 1
        additions = [f"{key} = {value}\n" for key, value in remaining.items()]
        new_lines[insert_at:insert_at] = additions

    tmp = path.with_suffix(".conf.tmp")
    tmp.write_text("".join(new_lines), encoding="utf-8")
    try:
        os.chmod(tmp, mode)
    except OSError:
        pass
    os.replace(tmp, path)

    global _manager_config_cache
    _manager_config_cache = None
