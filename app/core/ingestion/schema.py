"""Declarative description of export formats (loaded from config/ingestion_schemas.yaml)."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.enums import Provider, ResourceType, UploadKind

ISO_FORMAT = "iso"  # date_formats entry meaning datetime.fromisoformat
type IdCase = Literal["lower", "preserve"]
type ClassifiedField = Literal["resource_id", "usage_type", "service_name"]


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceSchema(_Frozen):
    """How to recognize one export format and map its rows to a normalized record."""

    name: str
    kind: UploadKind
    provider: Provider | None = None
    provider_field: str | None = None
    signature: tuple[str, ...] = Field(min_length=1)
    fields: dict[str, str | tuple[str, ...]]
    constants: dict[str, str] = Field(default_factory=dict)
    include_only: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    skip_if_missing: tuple[str, ...] = ()
    tag_prefix: str | None = None
    tags_json_field: str | None = None
    date_formats: tuple[str, ...] = (ISO_FORMAT,)
    default_currency: str | None = None

    @model_validator(mode="after")
    def _exactly_one_provider_source(self) -> Self:
        if (self.provider is None) == (self.provider_field is None):
            raise ValueError(f"schema {self.name}: set exactly one of 'provider' or 'provider_field'")
        return self

    def paths(self, field: str) -> tuple[str, ...]:
        """Candidate source paths for a normalized field (empty if the format has no such column)."""
        configured = self.fields.get(field, ())
        return (configured,) if isinstance(configured, str) else configured


class ResourceTypeRule(_Frozen):
    """Maps a regex over a normalized field to a resource type (first matching rule wins)."""

    provider: Provider
    field: ClassifiedField
    pattern: str
    resource_type: ResourceType


class IngestionConfig(_Frozen):
    """All ingestion formats plus classification and ID-canonicalization rules."""

    id_case: dict[Provider, IdCase]
    schemas: tuple[SourceSchema, ...] = Field(min_length=1)
    resource_type_rules: tuple[ResourceTypeRule, ...]
