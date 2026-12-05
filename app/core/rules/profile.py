"""Per-resource view of the ingested data, and the context rules evaluate it in."""

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.core.enums import Provider, ResourceType
from app.core.records import InventoryRecord, MetricRecord


@dataclass(frozen=True, slots=True)
class UsageStats:
    """Totals of one usage type of one resource."""

    cost: Decimal
    quantity: Decimal
    active_days: int


@dataclass(frozen=True, slots=True)
class ResourceProfile:
    """Everything known about one resource: billing aggregates, inventory and metrics."""

    provider: Provider
    resource_id: str
    resource_type: ResourceType
    region: str | None
    resource_group: str | None
    currency: str | None
    usage: Mapping[str, UsageStats]
    first_seen: date | None
    last_seen: date | None
    avg_daily_cost: Decimal
    inventory: InventoryRecord | None
    metric: MetricRecord | None

    def usage_matching(self, patterns: Iterable[re.Pattern[str]]) -> dict[str, UsageStats]:
        """Usage types (with their stats) matching any of the patterns. O(u·p)."""
        compiled = tuple(patterns)
        return {name: stats for name, stats in self.usage.items() if any(p.search(name) for p in compiled)}


def total_quantity(usage: Mapping[str, UsageStats]) -> Decimal:
    """Sum of quantities over usage types."""
    return sum((stats.quantity for stats in usage.values()), Decimal(0))


def max_active_days(usage: Mapping[str, UsageStats]) -> int:
    """Most billed days of any of the usage types (0 when empty)."""
    return max((stats.active_days for stats in usage.values()), default=0)


class AnalysisContext:
    """The profiles of one analysis run, indexed by resource type and by resource group."""

    def __init__(self, reference_date: date, profiles: Iterable[ResourceProfile]) -> None:
        self.reference_date = reference_date
        self.profiles = tuple(profiles)
        by_type: defaultdict[ResourceType, list[ResourceProfile]] = defaultdict(list)
        group_types: defaultdict[tuple[Provider, str], set[ResourceType]] = defaultdict(set)
        for profile in self.profiles:
            by_type[profile.resource_type].append(profile)
            if profile.resource_group is not None:
                group_types[(profile.provider, profile.resource_group)].add(profile.resource_type)
        self._by_type = {kind: tuple(items) for kind, items in by_type.items()}
        self._group_types = {key: frozenset(kinds) for key, kinds in group_types.items()}

    def of_types(self, resource_types: Iterable[ResourceType]) -> Iterator[ResourceProfile]:
        """Profiles of the given resource types (dict lookup, no scan)."""
        for resource_type in resource_types:
            yield from self._by_type.get(resource_type, ())

    def types_in_group(self, provider: Provider, resource_group: str) -> frozenset[ResourceType]:
        """Resource types present in a resource group."""
        return self._group_types.get((provider, resource_group), frozenset())
