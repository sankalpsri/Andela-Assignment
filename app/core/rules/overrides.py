"""Rule customization: turn rules on or off and change their numeric thresholds.

Overrides are stored per rule and applied on top of `rules.*` from configuration. Only the numeric
parameters of each rule are tunable; patterns and resource types stay in configuration.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

import pydantic
from annotated_types import Ge, Gt, Le, Lt

from app.core.errors import ValidationError
from app.core.rules.config import RuleConfig, RulesConfig

NUMERIC_TYPES = (int, float)  # parameter annotations that can be tuned


@dataclass(frozen=True, slots=True)
class RuleOverride:
    """A saved customization of one rule."""

    rule_id: str
    is_enabled: bool
    params: Mapping[str, float]
    updated_by: str
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class RuleParam:
    """One tunable parameter with its current value, configured default and bounds."""

    name: str
    value: float
    default: float
    is_integer: bool
    minimum: float | None
    is_minimum_exclusive: bool
    maximum: float | None


@dataclass(frozen=True, slots=True)
class RuleSettings:
    """The effective settings of one rule."""

    rule_id: str
    is_enabled: bool
    params: tuple[RuleParam, ...]
    updated_by: str | None
    updated_at: datetime | None


def tunable_rules(config: RulesConfig) -> list[str]:
    """Rule ids that have their own parameter group in `rules.*`, in declaration order."""
    return [name for name in type(config).model_fields if isinstance(getattr(config, name), RuleConfig)]


def _bound(field: pydantic.fields.FieldInfo, kind: type, attr: str) -> float | None:
    """The field's `Ge`/`Gt`/`Le`/`Lt` constraint value, if it has one."""
    return next((float(getattr(item, attr)) for item in field.metadata if isinstance(item, kind)), None)


def _param(name: str, field: pydantic.fields.FieldInfo, default: float, value: float) -> RuleParam:
    inclusive_min, exclusive_min = _bound(field, Ge, "ge"), _bound(field, Gt, "gt")
    inclusive_max, exclusive_max = _bound(field, Le, "le"), _bound(field, Lt, "lt")
    return RuleParam(
        name=name,
        value=value,
        default=default,
        is_integer=field.annotation is int,
        minimum=inclusive_min if inclusive_min is not None else exclusive_min,
        is_minimum_exclusive=inclusive_min is None and exclusive_min is not None,
        maximum=inclusive_max if inclusive_max is not None else exclusive_max,
    )


def _params(defaults: RuleConfig, current: RuleConfig) -> tuple[RuleParam, ...]:
    return tuple(
        _param(name, field, float(getattr(defaults, name)), float(getattr(current, name)))
        for name, field in type(defaults).model_fields.items()
        if field.annotation in NUMERIC_TYPES
    )


def with_params(group: RuleConfig, params: Mapping[str, float]) -> RuleConfig:
    """`group` with `params` applied and validated against the group's own constraints.

    Raises:
        ValidationError: if a parameter is unknown, not numeric, or out of range.
    """
    tunable = {name for name, field in type(group).model_fields.items() if field.annotation in NUMERIC_TYPES}
    unknown = sorted(set(params) - tunable)
    if unknown:
        raise ValidationError(f"unknown parameter(s): {', '.join(unknown)}; tunable: {', '.join(sorted(tunable))}")
    try:
        return type(group).model_validate({**group.model_dump(), **params})
    except pydantic.ValidationError as exc:  # translate: bad threshold → domain validation error
        problems = "; ".join(f"{'.'.join(map(str, error['loc']))}: {error['msg']}" for error in exc.errors())
        raise ValidationError(f"invalid rule parameter: {problems}") from exc


def apply_overrides(base: RulesConfig, overrides: Iterable[RuleOverride]) -> RulesConfig:
    """`base` with every override applied (enabled flags and parameters).

    Raises:
        ValidationError: if a stored parameter no longer passes the rule's constraints.
    """
    tunable = tunable_rules(base)
    by_rule = {override.rule_id: override for override in overrides if override.rule_id in tunable}
    groups = {rule_id: with_params(getattr(base, rule_id), override.params) for rule_id, override in by_rule.items()}
    kept = [rule_id for rule_id in base.enabled if rule_id not in by_rule or by_rule[rule_id].is_enabled]
    added = [
        rule_id for rule_id in tunable
        if rule_id not in base.enabled and rule_id in by_rule and by_rule[rule_id].is_enabled
    ]  # fmt: skip
    return base.model_copy(update={**groups, "enabled": (*kept, *added)})


def describe(base: RulesConfig, overrides: Iterable[RuleOverride]) -> list[RuleSettings]:
    """Effective settings of every tunable rule, defaults included.

    Raises:
        ValidationError: if a stored parameter no longer passes the rule's constraints.
    """
    saved = {override.rule_id: override for override in overrides}
    effective = apply_overrides(base, saved.values())
    return [
        RuleSettings(
            rule_id=rule_id,
            is_enabled=rule_id in effective.enabled,
            params=_params(getattr(base, rule_id), getattr(effective, rule_id)),
            updated_by=saved[rule_id].updated_by if rule_id in saved else None,
            updated_at=saved[rule_id].updated_at if rule_id in saved else None,
        )
        for rule_id in tunable_rules(base)
    ]
