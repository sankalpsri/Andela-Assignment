"""One pass over line items into per-resource profiles, joined with inventory and metrics by key."""

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

import structlog

from app.core.enums import Provider, ResourceType
from app.core.interfaces import Clock
from app.core.records import InventoryRecord, LineItemRecord, MetricRecord
from app.core.rules.profile import AnalysisContext, ResourceProfile, UsageStats

logger = structlog.stdlib.get_logger(__name__)

type ResourceKey = tuple[Provider, str]


@dataclass(frozen=True, slots=True)
class AggregationSettings:
    """Windows used to build profiles (from `rules.*`)."""

    reference_date: date | None
    savings_window_days: int
    active_within_days: int
    resource_group_patterns: Mapping[Provider, re.Pattern[str]]


@dataclass
class _Accumulator:
    """Mutable running totals for one resource while line items stream in."""

    resource_type: str
    region: str | None
    currency: str
    cost: defaultdict[str, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    quantity: defaultdict[str, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    days: defaultdict[str, set[date]] = field(default_factory=lambda: defaultdict(set))
    daily_cost: defaultdict[date, Decimal] = field(default_factory=lambda: defaultdict(Decimal))

    def add(self, item: LineItemRecord) -> None:
        day = item.charge_period_start.date()
        self.cost[item.usage_type] += item.billed_cost
        self.quantity[item.usage_type] += item.usage_quantity or Decimal(0)
        self.days[item.usage_type].add(day)
        self.daily_cost[day] += item.billed_cost

    def summary(self, window_start: date) -> "_BillingSummary":
        """Freeze the totals; the average daily cost covers billed days since `window_start`."""
        usage = {name: UsageStats(cost, self.quantity[name], len(self.days[name])) for name, cost in self.cost.items()}
        recent = [cost for day, cost in self.daily_cost.items() if day >= window_start]
        average = sum(recent, Decimal(0)) / len(recent) if recent else Decimal(0)
        return _BillingSummary(self.region, self.currency, usage, min(self.daily_cost), max(self.daily_cost), average)


@dataclass(frozen=True, slots=True)
class _BillingSummary:
    """Billing facts of one resource (all empty for inventory-only resources)."""

    region: str | None = None
    currency: str | None = None
    usage: Mapping[str, UsageStats] = field(default_factory=dict)
    first_seen: date | None = None
    last_seen: date | None = None
    avg_daily_cost: Decimal = Decimal(0)


_NO_BILLING = _BillingSummary()


class UsageAggregator:
    """Builds the `AnalysisContext`. O(n) in line items plus O(r) dict joins for r resources."""

    def __init__(self, settings: AggregationSettings, clock: Clock) -> None:
        self._settings = settings
        self._clock = clock

    def build(
        self,
        line_items: Iterable[LineItemRecord],
        inventory: Iterable[InventoryRecord],
        metrics: Iterable[MetricRecord],
    ) -> AnalysisContext:
        """Aggregate billing per resource and attach inventory and metrics.

        Raises:
            ValueError: if a stored resource type is not a known `ResourceType`.
        """
        billed = self._accumulate(line_items)
        inventory_by_key = {(record.provider, record.resource_id): record for record in inventory}
        metrics_by_key = {(record.provider, record.resource_id): record for record in metrics}
        reference = self._reference_date(billed)
        stale_before = reference - timedelta(days=self._settings.active_within_days)
        window_start = reference - timedelta(days=self._settings.savings_window_days - 1)
        profiles = [
            self._profile(key, billed.get(key), inventory_by_key.get(key), metrics_by_key.get(key), window_start)
            for key in sorted(billed.keys() | inventory_by_key.keys())
            if not _is_stale(billed.get(key), stale_before)
        ]
        logger.info("profiles_built", resources=len(profiles), reference_date=reference.isoformat())
        return AnalysisContext(reference, profiles)

    @staticmethod
    def _accumulate(line_items: Iterable[LineItemRecord]) -> dict[ResourceKey, _Accumulator]:
        billed: dict[ResourceKey, _Accumulator] = {}
        for item in line_items:
            key = (item.provider, item.resource_id)
            accumulator = billed.get(key) or billed.setdefault(
                key, _Accumulator(item.resource_type, item.region, item.currency)
            )
            accumulator.add(item)
        return billed

    def _reference_date(self, billed: Mapping[ResourceKey, _Accumulator]) -> date:
        """G1: configured date, else the latest billed day, else today."""
        latest = max((max(acc.daily_cost) for acc in billed.values()), default=None)
        return self._settings.reference_date or latest or self._clock.now().date()

    def _profile(
        self,
        key: ResourceKey,
        billed: _Accumulator | None,
        inventory: InventoryRecord | None,
        metric: MetricRecord | None,
        window_start: date,
    ) -> ResourceProfile:
        provider, resource_id = key
        summary = billed.summary(window_start) if billed else _NO_BILLING
        source = next(record for record in (inventory, billed) if record is not None)  # key came from one of them
        return ResourceProfile(
            provider=provider,
            resource_id=resource_id,
            resource_type=ResourceType(source.resource_type),
            region=summary.region,
            resource_group=self._resource_group(provider, resource_id),
            currency=summary.currency,
            usage=summary.usage,
            first_seen=summary.first_seen,
            last_seen=summary.last_seen,
            avg_daily_cost=summary.avg_daily_cost,
            inventory=inventory,
            metric=metric,
        )

    def _resource_group(self, provider: Provider, resource_id: str) -> str | None:
        """G4: resource group parsed from the resource ID with the provider's configured pattern."""
        pattern = self._settings.resource_group_patterns.get(provider)
        match = pattern.search(resource_id) if pattern else None
        return match.group(1).lower() if match else None


def _is_stale(billed: _Accumulator | None, stale_before: date) -> bool:
    """E3: a billed resource with no charge since `stale_before` is treated as already deleted."""
    return billed is not None and max(billed.daily_cost) < stale_before
