"""Shared Pydantic configuration for request (Create) and response (Read) models."""

from pydantic import BaseModel, ConfigDict


class CreateModel(BaseModel):
    """Inbound payloads: unknown fields are rejected, whitespace trimmed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ReadModel(BaseModel):
    """Outbound payloads: built from ORM objects."""

    model_config = ConfigDict(from_attributes=True)
