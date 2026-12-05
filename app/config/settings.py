"""Typed application settings.

Values come from environment variables or a `.env` file; the field defaults below are the
documented defaults (see doc/configuration.md). Nothing else in the codebase hardcodes them.
"""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Root settings object. Nested groups (rules, ingestion, ...) are added per milestone."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    app_name: str = "Cloud Cost Optimizer & Remediation Engine"
    app_version: str = "0.1.0"
    environment: str = "dev"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./data/app.db"
    database_echo: bool = False
    database_pool_pre_ping: bool = True
    sqlite_journal_mode: Literal["WAL", "DELETE", "TRUNCATE", "MEMORY"] = "WAL"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance (cached). Tests pass their own Settings to `create_app`."""
    return Settings()
