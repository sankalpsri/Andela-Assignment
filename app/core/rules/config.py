"""Rule configuration (validated at startup as part of `Settings.rules`)."""

import re
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.core.enums import Provider, ResourceType

type Patterns = tuple[re.Pattern[str], ...]
type ProviderPatterns = dict[Provider, Patterns]


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _RuleConfig(_Frozen):
    resource_types: frozenset[ResourceType] = Field(min_length=1)


class UnattachedDiskConfig(_RuleConfig):
    """`unattached_disk` parameters."""

    unattached_states: frozenset[str]
    min_active_days: int = Field(gt=0)
    io_metered_usage_patterns: ProviderPatterns
    io_usage_patterns: ProviderPatterns


class IdlePublicIpConfig(_RuleConfig):
    """`idle_public_ip` parameters."""

    unattached_states: frozenset[str]
    idle_usage_patterns: Patterns
    in_use_usage_patterns: Patterns
    min_idle_days: int = Field(gt=0)
    group_peer_types: frozenset[ResourceType] = Field(min_length=1)


class IdleVmConfig(_RuleConfig):
    """`idle_vm` parameters."""

    cpu_threshold_pct: float = Field(gt=0, le=100)
    min_period_days: int = Field(gt=0)
    min_active_days: int = Field(gt=0)
    min_hours_per_day: float = Field(gt=0, le=24)
    max_network_gb_per_day: float = Field(ge=0)
    compute_usage_patterns: ProviderPatterns
    network_usage_patterns: ProviderPatterns


class OldSnapshotConfig(_RuleConfig):
    """`old_snapshot` parameters."""

    max_age_days: int = Field(gt=0)


class RulesConfig(_Frozen):
    """All rule settings (`rules.*`)."""

    enabled: tuple[str, ...]
    reference_date: date | None
    days_per_month: int = Field(gt=0)
    savings_window_days: int = Field(gt=0)
    active_within_days: int = Field(ge=0)
    resource_group_patterns: dict[Provider, re.Pattern[str]]
    unattached_disk: UnattachedDiskConfig
    idle_public_ip: IdlePublicIpConfig
    idle_vm: IdleVmConfig
    old_snapshot: OldSnapshotConfig
