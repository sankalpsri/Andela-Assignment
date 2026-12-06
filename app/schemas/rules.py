"""Rule customization requests and responses."""

from datetime import datetime
from typing import Annotated

from pydantic import Field, StringConstraints

from app.schemas.base import CreateModel, ReadModel

MAX_PARAMS = 32  # far above the largest rule (idle_vm has 5 tunable parameters)
ParamName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]


class RuleParamRead(ReadModel):
    """One tunable parameter: current value, configured default and bounds."""

    name: str
    value: float
    default: float
    is_integer: bool
    minimum: float | None
    is_minimum_exclusive: bool
    maximum: float | None


class RuleSettingsRead(ReadModel):
    """The effective settings of one rule."""

    rule_id: str
    is_enabled: bool
    params: list[RuleParamRead]
    updated_by: str | None
    updated_at: datetime | None


class RuleSettingsList(ReadModel):
    """Every tunable rule (bounded by the rule registry, so not paginated)."""

    items: list[RuleSettingsRead]


class RuleSettingsUpdate(CreateModel):
    """New on/off state and parameter values; parameters left out keep their current value."""

    is_enabled: bool
    params: dict[ParamName, float] = Field(default_factory=dict, max_length=MAX_PARAMS)
