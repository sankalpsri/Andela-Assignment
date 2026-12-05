"""Analysis run response."""

from datetime import date

from app.core.enums import Confidence
from app.schemas.base import ReadModel


class RuleFailureRead(ReadModel):
    """A rule that failed on one resource."""

    rule_id: str
    resource_id: str
    error: str


class AnalysisReportRead(ReadModel):
    """Summary of one analysis run."""

    reference_date: date
    resources_analyzed: int
    findings_total: int
    findings_by_rule: dict[str, dict[Confidence, int]]
    failures: list[RuleFailureRead]
