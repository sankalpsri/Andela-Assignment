"""Each evidence strategy: waste, clear and no opinion."""

import re
from datetime import UTC, datetime, timedelta

import pytest

from app.core.enums import Confidence, Provider, ResourceType
from app.core.rules.strategies import (
    BilledAgeStrategy,
    ComputeWithoutNetworkStrategy,
    CpuMetricStrategy,
    InventoryAgeStrategy,
    InventoryAttachmentStrategy,
    MeteredIoStrategy,
    ResourceGroupPeerStrategy,
    UsagePatternStrategy,
)
from tests.factories import REFERENCE, context, inventory, metric, profile, usage_of

HIGH, SUSPECTED = Confidence.HIGH, Confidence.SUSPECTED


def _p(pattern: str) -> tuple[re.Pattern[str], ...]:
    return (re.compile(pattern),)


# --- inventory -------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("record", "expected"),
    [
        (inventory(state="available", attached_to=None), HIGH),
        (inventory(state="Unattached", attached_to=None), HIGH),
        (inventory(state="available", attached_to="i-1"), HIGH),  # state alone is enough
        (inventory(state="in-use", attached_to="i-1"), None),
    ],
)
def test_inventory_attachment(record: object, expected: Confidence | None) -> None:
    verdict = InventoryAttachmentStrategy(["available", "unattached"]).assess(profile(inventory=record), context())
    assert verdict is not None and verdict.confidence == expected


def test_inventory_strategies_abstain_without_inventory() -> None:
    assert InventoryAttachmentStrategy(["available"]).assess(profile(), context()) is None
    assert InventoryAgeStrategy(90).assess(profile(), context()) is None
    no_date = profile(inventory=inventory(created_at=None))
    assert InventoryAgeStrategy(90).assess(no_date, context()) is None


@pytest.mark.parametrize(("age_days", "expected"), [(90, HIGH), (89, None)])
def test_inventory_age(age_days: int, expected: Confidence | None) -> None:
    created = datetime(2026, 11, 30, tzinfo=UTC) - timedelta(days=age_days)
    verdict = InventoryAgeStrategy(90).assess(profile(inventory=inventory(created_at=created)), context())
    assert verdict is not None and verdict.confidence == expected and f"{age_days} days old" in verdict.evidence[0]


# --- metrics ---------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("cpu", "period", "expected_confidence", "has_verdict"),
    [(2.0, 30, HIGH, True), (40.0, 30, None, True), (2.0, 7, None, False)],
)
def test_cpu_metric(cpu: float, period: int, expected_confidence: Confidence | None, has_verdict: bool) -> None:
    verdict = CpuMetricStrategy(5.0, 14).assess(profile(metric=metric(cpu=cpu, period_days=period)), context())
    assert (verdict is not None) == has_verdict
    assert verdict is None or verdict.confidence == expected_confidence
    assert CpuMetricStrategy(5.0, 14).assess(profile(), context()) is None


# --- billing ---------------------------------------------------------------------------------------
IDLE, IN_USE = _p("(^|-)PublicIPv4:IdleAddress$"), _p("(^|-)PublicIPv4:InUseAddress$")


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        ({"EU-PublicIPv4:IdleAddress": ("1", "24", 30)}, "waste"),
        ({"PublicIPv4:IdleAddress": ("1", "24", 3)}, "none"),  # too few idle days, nothing in use
        ({"PublicIPv4:InUseAddress": ("1", "24", 30)}, "clear"),
        ({"PublicIPv4:IdleAddress": ("1", "24", 2), "PublicIPv4:InUseAddress": ("1", "24", 28)}, "clear"),
        ({}, "none"),
    ],
)
def test_usage_pattern(usage: dict[str, tuple[str, str, int]], expected: str) -> None:
    verdict = UsagePatternStrategy(IDLE, IN_USE, 7).assess(profile(usage=usage_of(usage)), context())
    outcome = "none" if verdict is None else ("waste" if verdict.confidence is HIGH else "clear")
    assert outcome == expected


STORAGE = {Provider.AWS: _p("(^|-)EBS:VolumeUsage$")}
IO = {Provider.AWS: _p("(^|-)EBS:VolumeIOUsage")}


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        ({"EBS:VolumeUsage": ("1", "1", 30)}, "waste"),
        ({"EBS:VolumeUsage": ("1", "1", 30), "EBS:VolumeIOUsage": ("0", "0", 30)}, "waste"),
        ({"EBS:VolumeUsage": ("1", "1", 30), "EBS:VolumeIOUsage": ("1", "5000", 30)}, "clear"),
        ({"EBS:VolumeUsage": ("1", "1", 10)}, "none"),  # billed too briefly
        ({"EBS:VolumeUsage.gp3": ("1", "1", 30)}, "none"),  # not IO-metered (R1)
    ],
)
def test_metered_io(usage: dict[str, tuple[str, str, int]], expected: str) -> None:
    verdict = MeteredIoStrategy(STORAGE, IO, 30).assess(profile(usage=usage_of(usage)), context())
    outcome = "none" if verdict is None else ("waste" if verdict.confidence is SUSPECTED else "clear")
    assert outcome == expected


def test_metered_io_abstains_for_providers_without_patterns() -> None:
    azure = profile(provider=Provider.AZURE, usage=usage_of({"Standard HDD Managed Disks": ("1", "1", 60)}))
    assert MeteredIoStrategy(STORAGE, IO, 30).assess(azure, context()) is None


COMPUTE = {Provider.AWS: _p("(^|-)BoxUsage"), Provider.AZURE: _p(".*")}
NETWORK = {Provider.AWS: _p("(^|-)DataTransfer-Out-Bytes$")}


def _compute_strategy() -> ComputeWithoutNetworkStrategy:
    return ComputeWithoutNetworkStrategy(COMPUTE, NETWORK, 14, 20, 0.1)


@pytest.mark.parametrize(
    ("usage", "is_waste"),
    [
        ({"BoxUsage:t3.medium": ("1", "720", 30)}, True),
        ({"BoxUsage:t3.medium": ("1", "720", 30), "DataTransfer-Out-Bytes": ("1", "1.5", 30)}, True),  # 0.05 GB/d
        ({"BoxUsage:t3.medium": ("1", "720", 30), "DataTransfer-Out-Bytes": ("9", "90", 30)}, False),
        ({"BoxUsage:t3.medium": ("1", "240", 30)}, False),  # 8 h/day: not always on
        ({"BoxUsage:t3.medium": ("1", "240", 10)}, False),  # too little history
    ],
)
def test_compute_without_network(usage: dict[str, tuple[str, str, int]], is_waste: bool) -> None:
    vm = profile(resource_type=ResourceType.VM, usage=usage_of(usage))
    verdict = _compute_strategy().assess(vm, context())
    assert (verdict is not None and verdict.confidence is SUSPECTED) == is_waste


def test_compute_heuristic_needs_a_network_pattern_for_the_provider() -> None:
    vm = profile(provider=Provider.AZURE, resource_type=ResourceType.VM, usage=usage_of({"D2s v3": ("1", "720", 30)}))
    assert _compute_strategy().assess(vm, context()) is None  # E2


@pytest.mark.parametrize(("days_ago", "expected"), [(119, SUSPECTED), (90, SUSPECTED), (29, None)])
def test_billed_age(days_ago: int, expected: Confidence | None) -> None:
    snapshot = profile(first_seen=REFERENCE - timedelta(days=days_ago))
    verdict = BilledAgeStrategy(90).assess(snapshot, context())
    assert verdict is not None and verdict.confidence == expected
    assert BilledAgeStrategy(90).assess(profile(first_seen=None), context()) is None


# --- topology --------------------------------------------------------------------------------------
def test_resource_group_peer() -> None:
    strategy = ResourceGroupPeerStrategy([ResourceType.VM])
    lonely_ip = profile(provider=Provider.AZURE, resource_type=ResourceType.PUBLIC_IP, resource_group="rg-net")
    ip_with_vm = profile(provider=Provider.AZURE, resource_type=ResourceType.PUBLIC_IP, resource_group="rg-app")
    vm = profile(provider=Provider.AZURE, resource_id="vm", resource_type=ResourceType.VM, resource_group="rg-app")
    ctx = context(lonely_ip, ip_with_vm, vm)
    verdict = strategy.assess(lonely_ip, ctx)
    assert verdict is not None and verdict.confidence is SUSPECTED and "rg-net" in verdict.evidence[0]
    assert strategy.assess(ip_with_vm, ctx) is None
    assert strategy.assess(profile(resource_type=ResourceType.PUBLIC_IP), ctx) is None  # no resource group
