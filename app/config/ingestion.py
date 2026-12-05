"""Loads and validates the ingestion format file (config/ingestion_schemas.yaml)."""

from pathlib import Path

import yaml
from pydantic import ValidationError as PydanticValidationError

from app.core.errors import ConfigurationError
from app.core.ingestion.schema import IngestionConfig


def load_ingestion_config(path: Path) -> IngestionConfig:
    """Parse the schema file.

    Raises:
        ConfigurationError: if the file is missing, not YAML, or does not match the schema model.
    """
    try:
        with path.open(encoding="utf-8") as handle:
            return IngestionConfig.model_validate(yaml.safe_load(handle))
    except (OSError, yaml.YAMLError, PydanticValidationError) as exc:
        raise ConfigurationError(f"invalid ingestion schema file {path}: {exc}") from exc
