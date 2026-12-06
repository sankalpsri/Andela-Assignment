"""A rule composed of an ordered chain of evidence strategies (first verdict wins)."""

from collections.abc import Iterable, Sequence, Set
from decimal import Decimal

from app.core.enums import ResourceType
from app.core.records import FindingRecord
from app.core.rules.base import EvidenceStrategy, Verdict
from app.core.rules.profile import AnalysisContext, ResourceProfile


class EvidenceRule:
    """`Rule` implementation: asks its strategies in order and turns a waste verdict into a finding."""

    def __init__(
        self,
        rule_id: str,
        resource_types: Iterable[ResourceType],
        strategies: Sequence[EvidenceStrategy],
        days_per_month: int,
    ) -> None:
        self._rule_id = rule_id
        self._resource_types = frozenset(resource_types)
        self._strategies = tuple(strategies)
        self._days_per_month = Decimal(days_per_month)

    @property
    def rule_id(self) -> str:
        """Rule identifier."""
        return self._rule_id

    @property
    def resource_types(self) -> Set[ResourceType]:
        """Resource types evaluated by this rule."""
        return self._resource_types

    def evaluate(self, profile: ResourceProfile, context: AnalysisContext) -> FindingRecord | None:
        """A finding when the first strategy with an opinion says waste. O(strategies)."""
        verdict = self._first_verdict(profile, context)
        if verdict is None or verdict.confidence is None:
            return None
        savings = profile.avg_daily_cost * self._days_per_month
        return FindingRecord(
            rule_id=self._rule_id,
            provider=profile.provider,
            resource_id=profile.resource_id,
            resource_type=profile.resource_type,
            region=profile.region,
            currency=profile.currency,
            confidence=verdict.confidence,
            est_monthly_savings=savings,
            evidence=(*verdict.evidence, _cost_evidence(profile, savings)),
        )

    def _first_verdict(self, profile: ResourceProfile, context: AnalysisContext) -> Verdict | None:
        verdicts = (strategy.assess(profile, context) for strategy in self._strategies)
        return next((verdict for verdict in verdicts if verdict is not None), None)


def _cost_evidence(profile: ResourceProfile, savings: Decimal) -> str:
    if profile.currency is None:
        return "No billing data: savings unknown"
    currency = profile.currency
    daily, monthly = f"{profile.avg_daily_cost:,.2f}", f"{savings:,.2f}"  # money shown to the cent
    return f"Average cost {daily} {currency}/day, about {monthly} {currency}/month"
