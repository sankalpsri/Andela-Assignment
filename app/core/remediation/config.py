"""Remediation templates (loaded from config/remediation_templates.yaml, validated at startup)."""

import re
import string
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.enums import Confidence, Provider, ResourceType

COMMON_VARIABLES = frozenset({"resource_id", "finding_id", "backup_name", "region"})
BACKUP_NAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,80}$")  # valid as an AWS AMI and an Azure snapshot name


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class StepTemplate(_Frozen):
    """One step: a CLI command and the equivalent Python SDK call."""

    title: str = Field(min_length=1)
    cli: str = Field(min_length=1)
    sdk: str = Field(min_length=1)
    destructive: bool = False
    commented: bool = False
    min_confidence: Confidence | None = None

    def placeholders(self) -> set[str]:
        """Variables used by the CLI and SDK templates."""
        return set(string.Template(self.cli).get_identifiers()) | set(string.Template(self.sdk).get_identifiers())


class GeneratorSpec(_Frozen):
    """Steps for one (provider, resource type) and the pattern its resource IDs must match."""

    provider: Provider
    resource_type: ResourceType
    id_pattern: re.Pattern[str]
    steps: tuple[StepTemplate, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _placeholders_are_known(self) -> Self:
        known = COMMON_VARIABLES | set(self.id_pattern.groupindex)
        unknown = set().union(*(step.placeholders() for step in self.steps)) - known
        if unknown:
            raise ValueError(f"{self.provider}/{self.resource_type}: unknown placeholders {sorted(unknown)}")
        return self


class RemediationTemplates(_Frozen):
    """The whole templates file."""

    backup_name_template: str = Field(min_length=1)
    region_patterns: dict[Provider, re.Pattern[str]]
    generators: tuple[GeneratorSpec, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _one_generator_per_kind(self) -> Self:
        keys = [(spec.provider, spec.resource_type) for spec in self.generators]
        duplicates = {key for key in keys if keys.count(key) > 1}
        if duplicates:
            raise ValueError(f"duplicate generators: {sorted(duplicates)}")
        return self
