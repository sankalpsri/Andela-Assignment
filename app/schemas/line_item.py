"""Billing line-item schemas (FOCUS-inspired)."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import AwareDatetime, Field

from app.core.enums import Provider
from app.core.field_limits import LONG_LEN, MEDIUM_LEN, RESOURCE_ID_LEN, SHORT_LEN
from app.schemas.base import CreateModel, ReadModel


class LineItemCreate(CreateModel):
    """Normalized billing line item to store."""

    upload_id: int = Field(gt=0)
    provider: Provider
    resource_id: str = Field(min_length=1, max_length=RESOURCE_ID_LEN)
    resource_type: str = Field(min_length=1, max_length=SHORT_LEN)
    service_name: str = Field(min_length=1, max_length=MEDIUM_LEN)
    region: str | None = Field(default=None, max_length=SHORT_LEN)
    usage_type: str = Field(min_length=1, max_length=LONG_LEN)
    charge_period_start: AwareDatetime
    billed_cost: Decimal = Field(max_digits=20, decimal_places=10)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    usage_quantity: Decimal | None = Field(default=None, max_digits=20, decimal_places=10)
    usage_unit: str | None = Field(default=None, max_length=SHORT_LEN)
    account_id: str | None = Field(default=None, max_length=MEDIUM_LEN)
    tags: dict[str, Any] = Field(default_factory=dict)


class LineItemRead(ReadModel):
    """Billing line item as returned by the API."""

    id: int
    upload_id: int
    provider: Provider
    resource_id: str
    resource_type: str
    service_name: str
    region: str | None
    usage_type: str
    charge_period_start: datetime
    billed_cost: Decimal
    currency: str
    usage_quantity: Decimal | None
    usage_unit: str | None
    account_id: str | None
    tags: dict[str, Any]
