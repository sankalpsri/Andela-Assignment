"""Results of an analysis run."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from app.core.enums import Confidence
from app.core.records import FindingRecord


@dataclass(frozen=True, slots=True)
class RuleFailure:
    """A rule that raised on one resource (reported; the analysis continues)."""

    rule_id: str
    resource_id: str
    error: str


@dataclass(frozen=True, slots=True)
class EngineResult:
    """Findings and failures of one engine run."""

    findings: tuple[FindingRecord, ...]
    failures: tuple[RuleFailure, ...]


@dataclass(frozen=True, slots=True)
class AnalysisReport:
    """Summary returned by `AnalysisService.run`."""

    reference_date: date
    resources_analyzed: int
    findings_total: int
    findings_by_rule: Mapping[str, Mapping[Confidence, int]]
    failures: tuple[RuleFailure, ...]
