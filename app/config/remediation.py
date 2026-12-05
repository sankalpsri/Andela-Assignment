"""Loads and validates the remediation templates file (config/remediation_templates.yaml)."""

from pathlib import Path

import yaml
from pydantic import ValidationError as PydanticValidationError

from app.core.errors import ConfigurationError
from app.core.remediation.config import RemediationTemplates


def load_remediation_templates(path: Path) -> RemediationTemplates:
    """Parse the templates file.

    Raises:
        ConfigurationError: if the file is missing, not YAML, or invalid (e.g. an unknown placeholder).
    """
    try:
        with path.open(encoding="utf-8") as handle:
            return RemediationTemplates.model_validate(yaml.safe_load(handle))
    except (OSError, yaml.YAMLError, PydanticValidationError) as exc:
        raise ConfigurationError(f"invalid remediation templates file {path}: {exc}") from exc
