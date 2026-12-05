"""Typed application settings.

Sources, highest priority first: constructor arguments (tests), environment variables, `.env`,
then the YAML defaults file (`config/defaults.yaml`, or the path in `APP_CONFIG_FILE`).
No setting has a default in code: a missing value fails fast at startup.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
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
