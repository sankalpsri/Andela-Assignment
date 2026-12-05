"""UsageAggregator and AnalysisContext."""

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.core.enums import Provider, ResourceType
from app.core.records import InventoryRecord, LineItemRecord, MetricRecord
from app.core.rules.aggregator import UsageAggregator
from app.core.rules.profile import AnalysisContext
from tests.factories import REFERENCE, FixedClock, aggregation, daily, inventory, line_item, metric

CLOCK = FixedClock(datetime(2027, 1, 15, 12, tzinfo=UTC))
AZ_IP = "/subscriptions/0/resourcegroups/rg-net/providers/microsoft.network/publicipaddresses/ip-1"
AZ_VM = "/subscriptions/0/resourcegroups/rg-app/providers/microsoft.compute/virtualmachines/vm-1"


def _build(
    line_items: Iterable[LineItemRecord] = (),
    inventory_records: Iterable[InventoryRecord] = (),
    metrics: Iterable[MetricRecord] = (),
    **settings: Any,
) -> AnalysisContext:
    return UsageAggregator(aggregation(**settings), CLOCK).build(line_items, inventory_records, metrics)


def test_usage_stats_and_billing_window() -> None:
    items = [
        *daily(10, usage_type="BoxUsage:t3", resource_id="i-1", resource_type=ResourceType.VM, quantity="24"),
        *daily(3, usage_type="DataTransfer-Out-Bytes", resource_id="i-1", resource_type=ResourceType.VM, cost="0.5"),
    ]
    (profile,) = _build(items).profiles
    assert profile.usage["BoxUsage:t3"].active_days == 10
    assert profile.usage["BoxUsage:t3"].quantity == Decimal(240)
    assert profile.usage["DataTransfer-Out-Bytes"].cost == Decimal("1.5")
    assert (profile.first_seen, profile.last_seen) == (REFERENCE - timedelta(days=9), REFERENCE)
    assert profile.currency == "USD" and profile.region == "us-east-1"


def test_average_daily_cost_uses_only_the_savings_window() -> None:
    old = daily(5, end=REFERENCE - timedelta(days=40), cost="100")
    recent = daily(10, cost="2")
    (profile,) = _build([*old, *recent]).profiles
    assert profile.avg_daily_cost == Decimal(2)


def test_reference_date_from_data_config_or_clock() -> None:
    assert _build(daily(1)).reference_date == REFERENCE
    assert _build(daily(1), reference_date=date(2026, 12, 1)).reference_date == date(2026, 12, 1)
    assert _build().reference_date == CLOCK.instant.date()


def test_stale_billed_resources_are_skipped_but_inventory_only_kept() -> None:
    items = [*daily(5), *daily(5, end=REFERENCE - timedelta(days=10), resource_id="vol-gone")]
    profiles = _build(items, [inventory(resource_id="vol-inv", state="available", attached_to=None)]).profiles
    assert [p.resource_id for p in profiles] == ["vol-1", "vol-inv"]
    only_inventory = profiles[1]
    assert only_inventory.usage == {} and only_inventory.first_seen is None and only_inventory.currency is None


def test_inventory_and_metrics_are_joined_by_key() -> None:
    items = daily(2, resource_id="i-1", resource_type=ResourceType.VM)
    (profile,) = _build(items, [], [metric("i-1"), metric("i-unknown")]).profiles
    assert profile.metric is not None and profile.metric.avg_cpu_pct == 2.0
    assert profile.inventory is None


def test_inventory_resource_type_wins() -> None:
    items = daily(2, resource_type=ResourceType.OTHER)
    (profile,) = _build(items, [inventory()]).profiles
    assert profile.resource_type is ResourceType.DISK


def test_resource_groups_are_parsed_and_indexed() -> None:
    items = [
        *daily(2, resource_id=AZ_IP, provider=Provider.AZURE, resource_type=ResourceType.PUBLIC_IP),
        *daily(2, resource_id=AZ_VM, provider=Provider.AZURE, resource_type=ResourceType.VM),
        *daily(2, resource_id="eipalloc-1", resource_type=ResourceType.PUBLIC_IP),
    ]
    context = _build(items)
    groups = {p.resource_id: p.resource_group for p in context.profiles}
    assert groups == {AZ_IP: "rg-net", AZ_VM: "rg-app", "eipalloc-1": None}
    assert context.types_in_group(Provider.AZURE, "rg-app") == {ResourceType.VM}
    assert context.types_in_group(Provider.AZURE, "rg-none") == frozenset()
    assert [p.resource_id for p in context.of_types({ResourceType.PUBLIC_IP})] == ["eipalloc-1", AZ_IP]


def test_missing_quantity_counts_as_zero() -> None:
    (profile,) = _build([line_item(quantity=None)]).profiles
    assert profile.usage["EBS:VolumeUsage.gp3"].quantity == 0
