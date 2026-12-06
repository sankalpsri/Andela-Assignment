"""Typed application settings.

Sources, highest priority first: constructor arguments (tests), environment variables, `.env`,
then the YAML defaults file (`config/defaults.yaml`, or the path in `APP_CONFIG_FILE`).
No setting has a default in code: a missing value fails fast at startup.
"""

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

from app.core.findings.config import FindingsConfig, SummaryConfig
from app.core.rules.config import RulesConfig

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE_ENV = "APP_CONFIG_FILE"
DEFAULT_CONFIG_FILE = PROJECT_ROOT / "config" / "defaults.yaml"
BYTES_PER_MB = 1024 * 1024  # unit conversion


def config_file_path() -> Path:
    """Path of the YAML defaults file (overridable through APP_CONFIG_FILE)."""
    return Path(os.environ.get(CONFIG_FILE_ENV, DEFAULT_CONFIG_FILE))


def project_path(path: Path) -> Path:
    """Absolute paths unchanged; relative paths resolved against the project root."""
    return path if path.is_absolute() else PROJECT_ROOT / path


class _Group(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LoggingSettings(_Group):
    """Structured logging."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    format: Literal["json", "console"]
    redact_keys: tuple[str, ...]
    redaction_mask: str


class HttpSettings(_Group):
    """HTTP transport concerns."""

    correlation_id_header: str
    correlation_id_pattern: str
    actor_header: str
    actor_pattern: str


class IngestionSettings(_Group):
    """Upload limits and the format-schema file."""

    schemas_file: Path
    max_upload_mb: int = Field(gt=0)
    chunk_size: int = Field(gt=0)
    rejected_sample_size: int = Field(ge=0)
    json_envelopes: tuple[str, ...]

    @property
    def schemas_path(self) -> Path:
        """Absolute path of the schema file (relative paths resolve against the project root)."""
        return project_path(self.schemas_file)

    @property
    def max_upload_bytes(self) -> int:
        """Upload size cap in bytes."""
        return self.max_upload_mb * BYTES_PER_MB


class PaginationSettings(_Group):
    """List endpoint paging."""

    default_limit: int = Field(gt=0)
    max_limit: int = Field(gt=0)


class SecuritySettings(_Group):
    """API authentication."""

    api_key: SecretStr | None
    api_key_header: str
    anonymous_environments: frozenset[str]


class RemediationSettings(_Group):
    """Remediation templates and script export."""

    templates_file: Path
    dry_run_default: bool
    export_page_size: int = Field(gt=0)
    filename_prefix: str = Field(pattern=r"^[A-Za-z0-9._-]{1,64}$")

    @property
    def templates_path(self) -> Path:
        """Absolute path of the templates file (relative paths resolve against the project root)."""
        return project_path(self.templates_file)


class ExecutionSettings(_Group):
    """Running approved remediation commands from the API (ADR 0004)."""

    enabled: bool
    confirm_phrase: str = Field(min_length=1, max_length=64)
    allowed_programs: frozenset[str] = Field(min_length=1)
    timeout_s: float = Field(gt=0)
    output_max_chars: int = Field(gt=0)
    max_findings: int = Field(gt=0)


class SyncTimeoutSettings(_Group):
    """Timeouts of cloud calls, in seconds."""

    connect_s: float = Field(gt=0)
    read_s: float = Field(gt=0)


class SyncRetrySettings(_Group):
    """Retries of transient cloud failures (exponential backoff with jitter)."""

    max_attempts: int = Field(ge=1, le=10)
    backoff_base_s: float = Field(gt=0)
    backoff_max_s: float = Field(gt=0)


class AwsSyncSettings(_Group):
    """AWS billing exports (CUR / Data Exports) in S3. Setting `bucket` turns the source on."""

    bucket: str | None = Field(pattern=r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
    prefix: str = Field(max_length=1024)
    region: str | None = Field(pattern=r"^[a-z]{2}(-[a-z]+)+-\d$")
    key_pattern: str
    max_files: int = Field(gt=0, le=1000)

    @field_validator("key_pattern")
    @classmethod
    def _is_regex(cls, value: str) -> str:
        try:
            re.compile(value)
        except re.error as exc:  # translate: settings errors must be ValueError to fail fast with a clear message
            raise ValueError(f"sync.aws.key_pattern is not a valid regex: {exc}") from exc
        return value

    @property
    def is_configured(self) -> bool:
        """True when the bucket is set."""
        return self.bucket is not None


class AzureSyncSettings(_Group):
    """Azure Cost Details API. Setting `scope` turns the source on."""

    scope: str | None = Field(pattern=r"^/(subscriptions|providers/Microsoft\.Billing)/[A-Za-z0-9/._:-]+$")
    management_url: str = Field(pattern=r"^https://[A-Za-z0-9.-]+$")
    api_version: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}(-preview)?$")
    metric: Literal["ActualCost", "AmortizedCost"]
    poll_interval_s: float = Field(gt=0)
    poll_timeout_s: float = Field(gt=0)
    allowed_blob_host_suffix: str = Field(pattern=r"^\.[A-Za-z0-9.-]+$")

    @property
    def is_configured(self) -> bool:
        """True when the scope is set."""
        return self.scope is not None


class SyncSettings(_Group):
    """Manual billing sync from the clouds (ADR 0003)."""

    lookback_days: int = Field(gt=0)
    max_lookback_days: int = Field(gt=0)
    timeout: SyncTimeoutSettings
    retry: SyncRetrySettings
    aws: AwsSyncSettings
    azure: AzureSyncSettings

    @model_validator(mode="after")
    def _lookback_within_max(self) -> Self:
        if self.lookback_days > self.max_lookback_days:
            raise ValueError("sync.lookback_days must not exceed sync.max_lookback_days")
        return self


class Settings(BaseSettings):
    """Root settings object. Nested groups are added per milestone."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
        frozen=True,
    )

    app_name: str
    app_version: str
    environment: str
    api_v1_prefix: str
    database_url: str
    database_echo: bool
    database_pool_pre_ping: bool
    sqlite_journal_mode: Literal["WAL", "DELETE", "TRUNCATE", "MEMORY"]
    logging: LoggingSettings
    http: HttpSettings
    ingestion: IngestionSettings
    pagination: PaginationSettings
    rules: RulesConfig
    findings: FindingsConfig
    summary: SummaryConfig
    security: SecuritySettings
    remediation: RemediationSettings
    execution: ExecutionSettings
    sync: SyncSettings

    @model_validator(mode="after")
    def _api_key_required_outside_anonymous_environments(self) -> Self:
        if self.security.api_key is None and self.environment not in self.security.anonymous_environments:
            raise ValueError(f"security.api_key must be set in environment '{self.environment}'")
        return self

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Add the YAML defaults file as the lowest-priority source."""
        yaml_defaults = YamlConfigSettingsSource(settings_cls, yaml_file=config_file_path(), yaml_file_encoding="utf-8")
        return init_settings, env_settings, dotenv_settings, file_secret_settings, yaml_defaults


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance (cached). Tests pass their own Settings to `create_app`."""
    return Settings()
