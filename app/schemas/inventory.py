"""Inventory schemas."""

from datetime import datetime

from pydantic import AwareDatetime, Field

from app.core.enums import Provider
from app.core.field_limits import RESOURCE_ID_LEN, SHORT_LEN
from app.schemas.base import CreateModel, ReadModel


class InventoryItemCreate(CreateModel):
    """Inventory record to store."""

    provider: Provider
    resource_id: str = Field(min_length=1, max_length=RESOURCE_ID_LEN)
    resource_type: str = Field(min_length=1, max_length=SHORT_LEN)
    state: str = Field(min_length=1, max_length=SHORT_LEN)
    attached_to: str | None = Field(default=None, max_length=RESOURCE_ID_LEN)
    created_at: AwareDatetime | None = None
    upload_id: int | None = Field(default=None, gt=0)


class InventoryItemRead(ReadModel):
    """Inventory record as returned by the API."""

    provider: Provider
    resource_id: str
    resource_type: str
    state: str
    attached_to: str | None
    created_at: datetime | None
    upload_id: int | None
