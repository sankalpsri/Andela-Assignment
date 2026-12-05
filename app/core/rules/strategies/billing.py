"""Strategies based on billing data only."""

from collections.abc import Mapping
from decimal import Decimal

from app.core.enums import Confidence, Provider
from app.core.rules.base import Verdict
from app.core.rules.config import Patterns, ProviderPatterns
from app.core.rules.profile import AnalysisContext, ResourceProfile, max_active_days, total_quantity

_NO_PATTERNS: Patterns = ()


def _for(patterns: Mapping[Provider, Patterns], provider: Provider) -> Patterns:
    return patterns.get(provider, _NO_PATTERNS)


class UsagePatternStrategy:
    """High-confidence waste when the provider bills an explicit "idle" usage type; clear on an "in use" one."""

    def __init__(self, waste_patterns: Patterns, clear_patterns: Patterns, min_days: int) -> None:
        self._waste = waste_patterns
        self._clear = clear_patterns
        self._min_days = min_days

    def assess(self, profile: ResourceProfile, context: AnalysisContext) -> Verdict | None:
        """No opinion when neither kind of usage type is billed."""
        idle = profile.usage_matching(self._waste)
        idle_days = max_active_days(idle)
        if idle_days >= self._min_days:
            return Verdict.waste(Confidence.HIGH, f"Billed as {', '.join(sorted(idle))} on {idle_days} days")
        in_use = profile.usage_matching(self._clear)
        return Verdict.clear(f"Billed as {', '.join(sorted(in_use))}") if in_use else None


class MeteredIoStrategy:
    """Suspected unattached disk: IO-metered storage billed for long enough with no IO billed (R1)."""

    def __init__(self, storage_patterns: ProviderPatterns, io_patterns: ProviderPatterns, min_active_days: int) -> None:
        self._storage = storage_patterns
        self._io = io_patterns
        self._min_active_days = min_active_days

    def assess(self, profile: ResourceProfile, context: AnalysisContext) -> Verdict | None:
        """No opinion for disk types that don't bill IO, or that were billed too briefly."""
        storage = profile.usage_matching(_for(self._storage, profile.provider))
        days = max_active_days(storage)
        if days < self._min_active_days:
            return None
        io_requests = total_quantity(profile.usage_matching(_for(self._io, profile.provider)))
        if io_requests > 0:
            return Verdict.clear(f"{io_requests:f} IO requests billed")
        return Verdict.waste(
            Confidence.SUSPECTED, f"Storage ({', '.join(sorted(storage))}) billed on {days} days with no IO billed"
        )


class ComputeWithoutNetworkStrategy:
    """Suspected idle VM: compute billed most of the day with almost no outbound traffic (R4)."""

    def __init__(
        self,
        compute_patterns: ProviderPatterns,
        network_patterns: ProviderPatterns,
        min_active_days: int,
        min_hours_per_day: float,
        max_network_gb_per_day: float,
    ) -> None:
        self._compute = compute_patterns
        self._network = network_patterns
        self._min_active_days = min_active_days
        self._min_hours = Decimal(str(min_hours_per_day))
        self._max_network = Decimal(str(max_network_gb_per_day))

    def assess(self, profile: ResourceProfile, context: AnalysisContext) -> Verdict | None:
        """No opinion without a network usage pattern for the provider (E2) or with too little history."""
        network_patterns = _for(self._network, profile.provider)
        compute = profile.usage_matching(_for(self._compute, profile.provider))
        days = max_active_days(compute)
        if not network_patterns or days < self._min_active_days:
            return None
        hours_per_day = total_quantity(compute) / days
        network_per_day = total_quantity(profile.usage_matching(network_patterns)) / days
        if hours_per_day < self._min_hours or network_per_day > self._max_network:
            return None
        return Verdict.waste(
            Confidence.SUSPECTED,
            f"Compute billed {hours_per_day:.1f} h/day on {days} days with {network_per_day:.3f} GB/day outbound",
            "Free in-zone traffic is not billed, so this is a heuristic (R4)",
        )


class BilledAgeStrategy:
    """Suspected old resource: first billed at least `max_age_days` before the reference date (R5)."""

    def __init__(self, max_age_days: int) -> None:
        self._max_age_days = max_age_days

    def assess(self, profile: ResourceProfile, context: AnalysisContext) -> Verdict | None:
        """No opinion without billing history."""
        if profile.first_seen is None:
            return None
        age = (context.reference_date - profile.first_seen).days
        evidence = f"First billed {profile.first_seen.isoformat()}, {age} days ago (limit {self._max_age_days})"
        if age < self._max_age_days:
            return Verdict.clear(evidence)
        return Verdict.waste(Confidence.SUSPECTED, evidence, "Age is known from billing history only (R5)")
