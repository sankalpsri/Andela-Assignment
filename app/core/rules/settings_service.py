"""Rule customization use cases: read, save and reset the overrides of `rules.*`."""

from collections.abc import Mapping

import structlog

from app.core.errors import NotFoundError
from app.core.interfaces import Clock, RuleOverrideStore, UnitOfWork
from app.core.rules.catalog import RULE_BUILDERS, RuleBuilder, build_rules
from app.core.rules.config import RulesConfig
from app.core.rules.engine import RuleEngine
from app.core.rules.overrides import RuleOverride, RuleSettings, apply_overrides, describe, tunable_rules, with_params

logger = structlog.stdlib.get_logger(__name__)


class RuleSettingsService:
    """Keeps rule overrides; the analysis reads the effective configuration on every run."""

    def __init__(self, unit_of_work: UnitOfWork[RuleOverrideStore], base: RulesConfig, clock: Clock) -> None:
        self._uow = unit_of_work
        self._base = base
        self._clock = clock

    def list(self) -> list[RuleSettings]:
        """Every tunable rule with its effective settings.

        Raises:
            ValidationError: if a stored parameter no longer passes the rule's constraints.
            PersistenceError: if the query fails.
        """
        with self._uow() as store:
            return describe(self._base, store.all())

    def effective(self) -> RulesConfig:
        """`rules.*` with the saved overrides applied.

        Raises:
            ValidationError: if a stored parameter no longer passes the rule's constraints.
            PersistenceError: if the query fails.
        """
        with self._uow() as store:
            return apply_overrides(self._base, store.all())

    def update(self, rule_id: str, is_enabled: bool, params: Mapping[str, float], actor: str) -> RuleSettings:
        """Save a rule's on/off state and parameters (merged with what was saved before).

        Raises:
            NotFoundError: if the rule is not tunable.
            ValidationError: if a parameter is unknown or out of range (nothing is saved).
            PersistenceError: if storing fails.
        """
        self._require(rule_id)
        with self._uow() as store:
            saved = {override.rule_id: override for override in store.all()}
            previous = saved[rule_id].params if rule_id in saved else {}
            merged = {**previous, **params}
            with_params(getattr(self._base, rule_id), merged)  # validate before saving
            store.save(RuleOverride(rule_id, is_enabled, merged, actor, self._clock.now()))
        logger.info("rule_settings_saved", rule_id=rule_id, enabled=is_enabled, params=sorted(merged))
        return self._one(rule_id)

    def reset(self, rule_id: str) -> RuleSettings:
        """Drop a rule's overrides: it goes back to the configured defaults.

        Raises:
            NotFoundError: if the rule is not tunable.
            PersistenceError: if storing fails.
        """
        self._require(rule_id)
        with self._uow() as store:
            store.delete(rule_id)
        logger.info("rule_settings_reset", rule_id=rule_id)
        return self._one(rule_id)

    def _require(self, rule_id: str) -> None:
        if rule_id not in tunable_rules(self._base):
            raise NotFoundError(f"rule {rule_id!r} not found")

    def _one(self, rule_id: str) -> RuleSettings:
        return next(settings for settings in self.list() if settings.rule_id == rule_id)


class ConfiguredRuleEngine:
    """Builds the rule engine from the effective (customized) rule settings, once per analysis run."""

    def __init__(self, settings: RuleSettingsService, builders: Mapping[str, RuleBuilder] = RULE_BUILDERS) -> None:
        self._settings = settings
        self._builders = builders

    def build(self) -> RuleEngine:
        """A rule engine over the currently enabled rules.

        Raises:
            ConfigurationError: if an enabled rule id has no builder.
            ValidationError: if a stored parameter no longer passes the rule's constraints.
            PersistenceError: if reading the overrides fails.
        """
        return RuleEngine(build_rules(self._settings.effective(), self._builders))
