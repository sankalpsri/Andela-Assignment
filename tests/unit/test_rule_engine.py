"""EvidenceRule chaining, the rule catalog and RuleEngine failure isolation."""

from collections.abc import Set
from decimal import Decimal

import pytest

from app.config.settings import Settings
from app.core.enums import Confidence, ResourceType
from app.core.errors import ConfigurationError
from app.core.records import FindingRecord
from app.core.rules.base import Verdict
from app.core.rules.catalog import RULE_BUILDERS, build_rules
from app.core.rules.engine import RuleEngine
from app.core.rules.profile import AnalysisContext, ResourceProfile
from app.core.rules.rule import EvidenceRule
from tests.factories import context, profile


class _Fixed:
    """Strategy returning a fixed verdict and counting calls."""

    def __init__(self, verdict: Verdict | None) -> None:
        self.verdict = verdict
        self.calls = 0

    def assess(self, profile: ResourceProfile, context: AnalysisContext) -> Verdict | None:
        self.calls += 1
        return self.verdict


def _rule(*strategies: _Fixed) -> EvidenceRule:
    return EvidenceRule("test_rule", [ResourceType.DISK], strategies, days_per_month=30)


def test_first_verdict_wins_and_builds_the_finding() -> None:
    later = _Fixed(Verdict.waste(Confidence.HIGH, "later"))
    rule = _rule(_Fixed(None), _Fixed(Verdict.waste(Confidence.SUSPECTED, "first")), later)
    finding = rule.evaluate(profile(avg_daily_cost=Decimal("2.5")), context())
    assert finding is not None and later.calls == 0
    assert (finding.rule_id, finding.confidence, finding.est_monthly_savings) == (
        "test_rule",
        Confidence.SUSPECTED,
        Decimal("75.0"),
    )
    assert finding.evidence == ("first", "Average cost 2.5000 USD/day, about 75.00 USD/month")


def test_clear_verdict_stops_the_chain() -> None:
    later = _Fixed(Verdict.waste(Confidence.HIGH, "later"))
    assert _rule(_Fixed(Verdict.clear("busy")), later).evaluate(profile(), context()) is None
    assert later.calls == 0


def test_no_opinion_anywhere_means_no_finding() -> None:
    assert _rule(_Fixed(None), _Fixed(None)).evaluate(profile(), context()) is None


def test_inventory_only_resource_has_unknown_savings() -> None:
    finding = _rule(_Fixed(Verdict.waste(Confidence.HIGH, "x"))).evaluate(
        profile(currency=None, avg_daily_cost=Decimal(0)), context()
    )
    assert finding is not None and finding.est_monthly_savings == 0
    assert finding.evidence[-1] == "No billing data: savings unknown"


def test_catalog_builds_enabled_rules_in_order() -> None:
    config = Settings(_env_file=None).rules
    rules = build_rules(config)
    assert [rule.rule_id for rule in rules] == list(config.enabled) == list(RULE_BUILDERS)
    assert {rule.rule_id: set(rule.resource_types) for rule in rules}["idle_vm"] == {ResourceType.VM}
    subset = config.model_copy(update={"enabled": ("old_snapshot",)})
    assert [rule.rule_id for rule in build_rules(subset)] == ["old_snapshot"]


def test_catalog_rejects_unknown_rule_ids() -> None:
    config = Settings(_env_file=None).rules.model_copy(update={"enabled": ("idle_vm", "idle_lb")})
    with pytest.raises(ConfigurationError, match="idle_lb"):
        build_rules(config)


class _Exploding:
    rule_id = "exploding"
    resource_types: Set[ResourceType] = frozenset({ResourceType.DISK})

    def evaluate(self, profile: ResourceProfile, context: AnalysisContext) -> FindingRecord | None:
        if profile.resource_id == "bad":
            raise ZeroDivisionError("boom")
        return None


def test_engine_isolates_failures_per_resource_and_rule() -> None:
    disks = [profile(resource_id="bad"), profile(resource_id="good")]
    vm = profile(resource_id="vm", resource_type=ResourceType.VM)
    waste = _rule(_Fixed(Verdict.waste(Confidence.HIGH, "x")))
    result = RuleEngine([_Exploding(), waste]).run(context(*disks, vm))
    assert [(f.rule_id, f.resource_id) for f in result.findings] == [("test_rule", "bad"), ("test_rule", "good")]
    assert [(f.rule_id, f.resource_id, f.error) for f in result.failures] == [
        ("exploding", "bad", "ZeroDivisionError: boom")
    ]
