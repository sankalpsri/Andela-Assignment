"""Rule customization: parameter discovery, validation, applying overrides, and the settings service."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import pytest

from app.config.settings import Settings
from app.core.errors import NotFoundError, ValidationError
from app.core.rules.overrides import RuleOverride, apply_overrides, describe, tunable_rules, with_params
from app.core.rules.settings_service import ConfiguredRuleEngine, RuleSettingsService
from tests.factories import FixedClock

NOW = datetime(2026, 12, 6, 9, tzinfo=UTC)


class MemoryStore:
    """In-memory `RuleOverrideStore`."""

    def __init__(self) -> None:
        self.rows: dict[str, RuleOverride] = {}

    def all(self) -> list[RuleOverride]:
        return list(self.rows.values())

    def save(self, override: RuleOverride) -> None:
        self.rows[override.rule_id] = override

    def delete(self, rule_id: str) -> None:
        self.rows.pop(rule_id, None)


class MemoryUnitOfWork:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    @contextmanager
    def __call__(self) -> Iterator[MemoryStore]:
        yield self.store


@pytest.fixture
def service(settings: Settings) -> RuleSettingsService:
    return RuleSettingsService(MemoryUnitOfWork(MemoryStore()), settings.rules, FixedClock(NOW))


def _override(rule_id: str, enabled: bool = True, **params: float) -> RuleOverride:
    return RuleOverride(rule_id, enabled, params, "ann", NOW)


def test_every_rule_group_is_tunable(settings: Settings) -> None:
    assert tunable_rules(settings.rules) == ["unattached_disk", "idle_public_ip", "idle_vm", "old_snapshot"]


def test_numeric_parameters_with_bounds(settings: Settings) -> None:
    idle_vm = next(item for item in describe(settings.rules, []) if item.rule_id == "idle_vm")
    params = {param.name: param for param in idle_vm.params}
    assert list(params) == [
        "cpu_threshold_pct", "min_period_days", "min_active_days", "min_hours_per_day", "max_network_gb_per_day"
    ]  # fmt: skip
    cpu = params["cpu_threshold_pct"]
    assert (cpu.value, cpu.default, cpu.is_integer, cpu.minimum, cpu.is_minimum_exclusive, cpu.maximum) == (
        5.0, 5.0, False, 0.0, True, 100.0
    )  # fmt: skip
    network = params["max_network_gb_per_day"]
    assert (network.minimum, network.is_minimum_exclusive, network.maximum) == (0.0, False, None)
    assert params["min_period_days"].is_integer
    assert idle_vm.is_enabled and idle_vm.updated_by is None


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"cpu_threshold_pct": 0}, "greater than 0"),
        ({"cpu_threshold_pct": 101}, "less than or equal to 100"),
        ({"min_period_days": 1.5}, "min_period_days"),
        ({"resource_types": 1}, "unknown parameter"),
        ({"nope": 1}, "unknown parameter"),
    ],
)
def test_invalid_parameters_are_refused(settings: Settings, params: dict[str, float], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        with_params(settings.rules.idle_vm, params)


def test_apply_overrides_changes_parameters_and_enabled_rules(settings: Settings) -> None:
    base = settings.rules.model_copy(update={"enabled": ("idle_vm", "old_snapshot")})
    effective = apply_overrides(
        base,
        [_override("old_snapshot", max_age_days=30), _override("idle_vm", enabled=False), _override("idle_public_ip")],
    )
    assert effective.enabled == ("old_snapshot", "idle_public_ip")
    assert effective.old_snapshot.max_age_days == 30
    assert effective.idle_vm == base.idle_vm  # disabled, parameters unchanged
    assert apply_overrides(base, [_override("unknown_rule")]) == base


def test_update_merges_saves_and_reports_who(service: RuleSettingsService) -> None:
    service.update("idle_vm", True, {"cpu_threshold_pct": 3}, "ann")
    saved = service.update("idle_vm", False, {"min_period_days": 7}, "bob")
    values = {param.name: param.value for param in saved.params}
    assert (values["cpu_threshold_pct"], values["min_period_days"]) == (3.0, 7.0)
    assert (saved.is_enabled, saved.updated_by, saved.updated_at) == (False, "bob", NOW)
    assert "idle_vm" not in service.effective().enabled


def test_invalid_update_saves_nothing(service: RuleSettingsService) -> None:
    with pytest.raises(ValidationError):
        service.update("old_snapshot", True, {"max_age_days": -1}, "ann")
    assert all(item.updated_by is None for item in service.list())


def test_reset_restores_the_defaults(service: RuleSettingsService) -> None:
    service.update("old_snapshot", False, {"max_age_days": 10}, "ann")
    reset = service.reset("old_snapshot")
    assert (reset.is_enabled, reset.params[0].value, reset.updated_by) == (True, 90.0, None)


def test_unknown_rules_are_not_found(service: RuleSettingsService) -> None:
    with pytest.raises(NotFoundError):
        service.update("nope", True, {}, "ann")
    with pytest.raises(NotFoundError):
        service.reset("nope")


def test_engine_follows_the_saved_settings(service: RuleSettingsService) -> None:
    engines = ConfiguredRuleEngine(service)
    assert len(engines.build()._rules) == 4  # inspecting the built engine
    service.update("idle_vm", False, {}, "ann")
    assert [rule.rule_id for rule in engines.build()._rules] == ["unattached_disk", "idle_public_ip", "old_snapshot"]
