"""Rule-engine extension points: evidence strategies, rules and their verdicts."""

from collections.abc import Set
from dataclasses import dataclass
from typing import Protocol, Self

from app.core.enums import Confidence, ResourceType
from app.core.records import FindingRecord
from app.core.rules.profile import AnalysisContext, ResourceProfile


@dataclass(frozen=True, slots=True)
class Verdict:
    """Outcome of one strategy: waste (with a confidence) or clear (`confidence` is None)."""

    confidence: Confidence | None
    evidence: tuple[str, ...]

    @classmethod
    def waste(cls, confidence: Confidence, *evidence: str) -> Self:
        """The resource is waste with this confidence."""
        return cls(confidence, evidence)

    @classmethod
    def clear(cls, *evidence: str) -> Self:
        """The resource is definitely in use; later strategies are not asked."""
        return cls(None, evidence)


class EvidenceStrategy(Protocol):
    """One kind of evidence (inventory, metrics, billing heuristic, ...)."""

    def assess(self, profile: ResourceProfile, context: AnalysisContext) -> Verdict | None:
        """A verdict, or None when this strategy has no data to judge the resource."""
        ...


class Rule(Protocol):
    """A waste-detection rule over resources of some types."""

    @property
    def rule_id(self) -> str:
        """Stable rule identifier (stored on findings)."""
        ...

    @property
    def resource_types(self) -> Set[ResourceType]:
        """Resource types this rule evaluates."""
        ...

    def evaluate(self, profile: ResourceProfile, context: AnalysisContext) -> FindingRecord | None:
        """A finding for the resource, or None."""
        ...
