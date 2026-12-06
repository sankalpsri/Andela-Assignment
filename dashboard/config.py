"""Typed dashboard settings: env (`DASHBOARD_*`), `.env`, then `config/dashboard.yaml`. No defaults in code."""

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE_ENV = "DASHBOARD_CONFIG_FILE"
DEFAULT_CONFIG_FILE = PROJECT_ROOT / "config" / "dashboard.yaml"


def config_file_path() -> Path:
    """Path of the dashboard YAML file (overridable through DASHBOARD_CONFIG_FILE)."""
    return Path(os.environ.get(CONFIG_FILE_ENV, DEFAULT_CONFIG_FILE))


class _Group(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TimeoutSettings(_Group):
    """HTTP timeouts in seconds."""

    connect_s: float = Field(gt=0)
    read_s: float = Field(gt=0)
    sync_read_s: float = Field(gt=0)
    execute_read_s: float = Field(gt=0)


class RetrySettings(_Group):
    """Retries of idempotent calls (exponential backoff with jitter)."""

    max_attempts: int = Field(ge=1, le=10)
    backoff_base_s: float = Field(gt=0)
    backoff_max_s: float = Field(gt=0)


class LabelSettings(_Group):
    """Display names for API values (rule IDs, providers, export formats, rule parameters, resource types)."""

    rules: dict[str, str]
    providers: dict[str, str]
    formats: dict[str, str]
    params: dict[str, str]
    resource_types: dict[str, str]


ThemeColor = Literal["red", "orange", "yellow", "green", "blue", "violet", "gray"]


class BadgeColorSettings(_Group):
    """Badge colors of finding statuses and confidences."""

    status: dict[str, ThemeColor]
    confidence: dict[str, ThemeColor]


class DashboardLoggingSettings(_Group):
    """Dashboard log level and renderer."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    format: Literal["console", "json"]


class DashboardSettings(BaseSettings):
    """Root dashboard settings."""

    model_config = SettingsConfigDict(
        env_prefix="DASHBOARD_",
        env_nested_delimiter="__",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    title: str = Field(min_length=1)
    api_base_url: str = Field(pattern=r"^https?://[^\s/]+(:\d+)?$")
    api_prefix: str = Field(pattern=r"^(/[A-Za-z0-9._-]+)*$")
    api_key: SecretStr | None
    api_key_header: str
    actor_header: str
    actor: str | None = Field(pattern=r"^[A-Za-z0-9._@ -]{1,128}$")
    page_size: int = Field(gt=0, le=200)
    days_per_month: int = Field(gt=0, le=31)
    recent_uploads: int = Field(gt=0, le=200)
    analyse_after_import: bool
    max_upload_mb: int = Field(gt=0, le=10_000)
    resource_id_display_len: int = Field(ge=8, le=1024)
    execute_confirm_phrase: str = Field(min_length=1, max_length=64)
    execute_dry_run_default: bool
    labels: LabelSettings
    badge_colors: BadgeColorSettings
    logging: DashboardLoggingSettings
    timeout: TimeoutSettings
    retry: RetrySettings

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Add the YAML file as the lowest-priority source."""
        yaml_defaults = YamlConfigSettingsSource(settings_cls, yaml_file=config_file_path(), yaml_file_encoding="utf-8")
        return init_settings, env_settings, dotenv_settings, file_secret_settings, yaml_defaults
