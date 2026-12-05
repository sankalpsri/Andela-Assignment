"""Registry of rule builders: a new rule is a new builder plus a registry entry (open/closed)."""

from collections.abc import Callable, Mapping

from app.core.errors import ConfigurationError
from app.core.rules.base import EvidenceStrategy, Rule
from app.core.rules.config import RulesConfig
from app.core.rules.rule import EvidenceRule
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

type RuleBuilder = Callable[[str, RulesConfig], Rule]


def _unattached_disk(rule_id: str, config: RulesConfig) -> Rule:
    rule = config.unattached_disk
    strategies: list[EvidenceStrategy] = [
        InventoryAttachmentStrategy(rule.unattached_states),
        MeteredIoStrategy(rule.io_metered_usage_patterns, rule.io_usage_patterns, rule.min_active_days),
    ]
    return EvidenceRule(rule_id, rule.resource_types, strategies, config.days_per_month)


def _idle_public_ip(rule_id: str, config: RulesConfig) -> Rule:
    rule = config.idle_public_ip
    strategies: list[EvidenceStrategy] = [
        UsagePatternStrategy(rule.idle_usage_patterns, rule.in_use_usage_patterns, rule.min_idle_days),
        InventoryAttachmentStrategy(rule.unattached_states),
        ResourceGroupPeerStrategy(rule.group_peer_types),
    ]
    return EvidenceRule(rule_id, rule.resource_types, strategies, config.days_per_month)


def _idle_vm(rule_id: str, config: RulesConfig) -> Rule:
    rule = config.idle_vm
    strategies: list[EvidenceStrategy] = [
        CpuMetricStrategy(rule.cpu_threshold_pct, rule.min_period_days),
        ComputeWithoutNetworkStrategy(
            rule.compute_usage_patterns,
            rule.network_usage_patterns,
            rule.min_active_days,
            rule.min_hours_per_day,
            rule.max_network_gb_per_day,
        ),
    ]
    return EvidenceRule(rule_id, rule.resource_types, strategies, config.days_per_month)


def _old_snapshot(rule_id: str, config: RulesConfig) -> Rule:
    rule = config.old_snapshot
    strategies: list[EvidenceStrategy] = [InventoryAgeStrategy(rule.max_age_days), BilledAgeStrategy(rule.max_age_days)]
    return EvidenceRule(rule_id, rule.resource_types, strategies, config.days_per_month)


RULE_BUILDERS: Mapping[str, RuleBuilder] = {
    "unattached_disk": _unattached_disk,
    "idle_public_ip": _idle_public_ip,
    "idle_vm": _idle_vm,
    "old_snapshot": _old_snapshot,
}


def build_rules(config: RulesConfig, builders: Mapping[str, RuleBuilder] = RULE_BUILDERS) -> list[Rule]:
    """Build the rules listed in `rules.enabled`, in that order.

    Raises:
        ConfigurationError: if an enabled rule id has no builder.
    """
    unknown = [rule_id for rule_id in config.enabled if rule_id not in builders]
    if unknown:
        raise ConfigurationError(f"unknown rule id(s) in rules.enabled: {', '.join(unknown)}")
    return [builders[rule_id](rule_id, config) for rule_id in config.enabled]
