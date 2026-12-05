"""Builders for rule-engine test data (deterministic, no I/O)."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.core.enums import Provider, ResourceType
from app.core.records import InventoryRecord, LineItemRecord, MetricRecord
from app.core.rules.aggregator import AggregationSettings
from app.core.rules.profile import AnalysisContext, ResourceProfile, UsageStats

REFERENCE = date(2026, 11, 30)
AZ_GROUP_PATTERN = re.compile("(?i)/resourcegroups/([^/]+)/")


@dataclass(frozen=True)
class FixedClock:
    """`Clock` returning a fixed instant."""

    instant: datetime

    def now(self) -> datetime:
        """The fixed instant."""
        return self.instant


def aggregation(**overrides: Any) -> AggregationSettings:
    """Aggregation settings with test defaults."""
    values: dict[str, Any] = {
        "reference_date": None,
        "savings_window_days": 30,
        "active_within_days": 3,
        "resource_group_patterns": {Provider.AZURE: AZ_GROUP_PATTERN},
    }
    return AggregationSettings(**{**values, **overrides})


def line_item(
    resource_id: str = "vol-1",
    day: date = REFERENCE,
    cost: str = "1",
    usage_type: str = "EBS:VolumeUsage.gp3",
    quantity: str | None = "1",
    resource_type: ResourceType = ResourceType.DISK,
    provider: Provider = Provider.AWS,
) -> LineItemRecord:
    """One line item on a day."""
    return LineItemRecord(
        provider=provider,
        resource_id=resource_id,
        resource_type=resource_type,
        service_name="svc",
        region="us-east-1",
        usage_type=usage_type,
        charge_period_start=datetime(day.year, day.month, day.day, tzinfo=UTC),
        billed_cost=Decimal(cost),
        currency="USD",
        usage_quantity=None if quantity is None else Decimal(quantity),
    )


def daily(days: int, end: date = REFERENCE, **kwargs: Any) -> list[LineItemRecord]:
    """The same charge on each of the `days` days ending at `end`."""
    return [line_item(day=end - timedelta(days=offset), **kwargs) for offset in range(days)]


def inventory(
    resource_id: str = "vol-1",
    state: str = "in-use",
    attached_to: str | None = "i-1",
    created_at: datetime | None = None,
    resource_type: ResourceType = ResourceType.DISK,
    provider: Provider = Provider.AWS,
) -> InventoryRecord:
    """One inventory record."""
    return InventoryRecord(provider, resource_id, resource_type, state, attached_to, created_at)


def metric(resource_id: str = "i-1", cpu: float = 2.0, period_days: int = 30) -> MetricRecord:
    """One CPU metric."""
    return MetricRecord(Provider.AWS, resource_id, cpu, period_days)


def profile(**overrides: Any) -> ResourceProfile:
    """A resource profile with neutral defaults (no usage, inventory or metrics)."""
    values: dict[str, Any] = {
        "provider": Provider.AWS,
        "resource_id": "res-1",
        "resource_type": ResourceType.DISK,
        "region": "us-east-1",
        "resource_group": None,
        "currency": "USD",
        "usage": {},
        "first_seen": REFERENCE - timedelta(days=29),
        "last_seen": REFERENCE,
        "avg_daily_cost": Decimal("2"),
        "inventory": None,
        "metric": None,
    }
    return ResourceProfile(**{**values, **overrides})


def usage_of(entries: Mapping[str, tuple[str, str, int]]) -> Mapping[str, UsageStats]:
    """Usage map from `{usage_type: (cost, quantity, days)}`."""
    return {name: UsageStats(Decimal(c), Decimal(q), d) for name, (c, q, d) in entries.items()}


def context(*profiles: ResourceProfile, reference: date = REFERENCE) -> AnalysisContext:
    """An analysis context over the profiles."""
    return AnalysisContext(reference, profiles)
