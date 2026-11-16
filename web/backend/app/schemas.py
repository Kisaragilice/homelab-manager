"""Pydantic request models."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class BackupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = Field(default=False, description="Must be true to actually run a backup")


class ActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = Field(default=False)


class StorageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    root: str = Field(min_length=1, max_length=1024)
    subdir: str | None = Field(default=None, max_length=64)
    confirm: bool = False


class RetentionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keep_daily: int = Field(ge=0, le=365)
    keep_weekly: int = Field(ge=0, le=365)
    weekly_day: str | None = None
    confirm: bool = False


class DeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    name: str
    confirm_name: str
    confirm_size: int = Field(ge=0)
    confirm: bool = False


class RestorePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    name: str


class RestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=8, max_length=128)
    confirm: bool = False
    restore_databases: bool = False
    acknowledge_overwrite: bool = False


class SchedulePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    frequency: str
    time: str
    weekday: str | None = None


class ScheduleRequest(SchedulePreviewRequest):
    confirm: bool = False


class ToggleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    confirm: bool = False
