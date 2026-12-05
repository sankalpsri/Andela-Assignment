"""Normalized, provider-neutral records produced by ingestion (FOCUS-inspired). Pure data, no I/O."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.core.enums import Confidence, Provider, ResourceType


@dataclass(frozen=True, slots=True)
class LineItemRecord:
    """One billing line item, normalized from any provider's export."""

    provider: Provider
    resource_id: str
    resource_type: str
    service_name: str
    region: str | None
    usage_type: str
    charge_period_start: datetime
    billed_cost: Decimal
    currency: str
    usage_quantity: Decimal | None = None
    usage_unit: str | None = None
    account_id: str | None = None
    tags: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class InventoryRecord:
    """Point-in-time state of a resource (attachment, lifecycle)."""

    provider: Provider
    resource_id: str
    resource_type: str
    state: str
    attached_to: str | None
    created_at: datetime | None


@dataclass(frozen=True, slots=True)
class MetricRecord:
    """Average utilization of a resource over a period."""

    provider: Provider
    resource_id: str
    avg_cpu_pct: float
    period_days: int


@dataclass(frozen=True, slots=True)
class RejectedRow:
    """A source row that could not be normalized (counted and sampled in the upload report)."""

    row_number: int
    reason: str


@dataclass(frozen=True, slots=True)
class FindingRecord:
    """A detected waste item, as produced by a rule (persisted in `findings`)."""

    rule_id: str
    provider: Provider
    resource_id: str
    resource_type: ResourceType
    region: str | None
    currency: str | None
    confidence: Confidence
    est_monthly_savings: Decimal
    evidence: tuple[str, ...]
