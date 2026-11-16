"""Read-only, secret-free view of the maintenance configuration."""

from __future__ import annotations

from .. import __version__
from ..config import PROJECT_ROOT, config_value, get_settings
from . import manager


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(value: str | None, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def snapshot() -> dict:
    settings = get_settings()
    telegram_env = PROJECT_ROOT / "config" / "telegram.env"
    try:
        telegram_present = telegram_env.is_file() and telegram_env.stat().st_size > 0
    except OSError:
        telegram_present = False

    notifications = manager.notifications()
    errors = manager.telegram_errors()
    latest_error = errors[-1] if errors else None

    return {
        "read_only": True,
        "server_name": config_value("general", "server_name", "Homelab"),
        "timezone": config_value("general", "timezone", "Asia/Jakarta"),
        "checks": {
            "arch_enabled": _bool(config_value("arch", "enabled", "true"), True),
            "aur_enabled": _bool(config_value("arch", "aur_enabled", "true"), True),
            "sync_timeout_seconds": _int(config_value("arch", "sync_timeout"), 300),
            "docker_enabled": _bool(config_value("docker", "enabled", "true"), True),
            "docker_timeout_seconds": _int(config_value("docker", "timeout"), 25),
        },
        "backup": {
            "keep_daily": _int(config_value("backup", "keep_daily"), 7),
            "keep_weekly": _int(config_value("backup", "keep_weekly"), 4),
            "weekly_day": config_value("backup", "weekly_day", "sunday"),
            "min_free_gb": _int(config_value("backup", "min_free_gb"), 10),
            "local_only": True,
        },
        "notify": {
            "notify_no_updates": _bool(config_value("notify", "notify_no_updates", "false")),
            "repeat_hours": _int(config_value("notify", "repeat_hours"), 24),
            "failure_repeat_minutes": _int(config_value("notify", "failure_repeat_minutes"), 60),
        },
        "telegram": {
            # The env file is never read; only its presence/size is checked.
            "configured": telegram_present,
            "env_file_present": telegram_present,
            "delivery_works": bool(notifications),
            "delivered_events": len(notifications),
            "last_delivery": max(
                (item.get("at") for item in notifications.values() if isinstance(item, dict) and item.get("at")),
                default=None,
            ),
            "recent_errors": len(errors),
            "last_error": (
                {"at": latest_error.get("at"), "key": latest_error.get("key"), "error": latest_error.get("error")}
                if isinstance(latest_error, dict)
                else None
            ),
        },
        "web": {
            "bind_host": settings.host,
            "port": settings.port,
            "root_path": settings.root_path or "/",
            "poll_ms": settings.poll_ms,
            "metrics_interval_seconds": settings.metrics_interval,
            "metrics_retention_days": settings.metrics_retention_days,
            "auth_enabled": settings.auth_enabled,
            "version": __version__,
        },
    }
