"""Remediation use cases: one finding's plan, and the script for all approved findings."""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

import structlog

from app.core.enums import FindingStatus, ScriptFormat
from app.core.errors import NotFoundError, RemediationError, ValidationError
from app.core.findings.models import FindingFilter, FindingView
from app.core.interfaces import Clock, UnitOfWork, WorkflowRepositories
from app.core.remediation.base import ScriptRenderer
from app.core.remediation.models import RemediationPlan, RenderedScript, ScriptBundle, SkippedFinding
from app.core.remediation.registry import GeneratorRegistry

logger = structlog.stdlib.get_logger(__name__)
EXPORTED_STATUS = FindingStatus.APPROVED  # security invariant (AGENTS §9): only approved findings are exported


@dataclass(frozen=True, slots=True)
class ExportOptions:
    """Script export settings (`remediation.*`)."""

    is_dry_run_default: bool
    page_size: int
    filename_prefix: str


class RemediationService:
    """Generates plans and scripts; never runs anything against a cloud (ADR 0002)."""

    def __init__(
        self,
        unit_of_work: UnitOfWork[WorkflowRepositories],
        generators: GeneratorRegistry,
        renderers: Iterable[ScriptRenderer],
        options: ExportOptions,
        clock: Clock,
    ) -> None:
        self._uow = unit_of_work
        self._generators = generators
        self._renderers: Mapping[ScriptFormat, ScriptRenderer] = {renderer.format: renderer for renderer in renderers}
        self._options = options
        self._clock = clock

    def plan(self, finding_id: int) -> RemediationPlan:
        """Steps to decommission one finding's resource (any status: a preview).

        Raises:
            NotFoundError: if the finding does not exist.
            RemediationError: if the kind is unsupported or the resource ID / region is invalid.
            PersistenceError: if the query fails.
        """
        with self._uow() as repositories:
            detail = repositories.findings.get(finding_id)
        if detail is None:
            raise NotFoundError(f"finding {finding_id} not found")
        return self._generators.for_finding(detail.finding).generate(detail.finding)

    def script(self, script_format: ScriptFormat) -> RenderedScript:
        """One script for every approved finding; findings that can't be generated are listed as skipped.

        Raises:
            ValidationError: if no finding is approved, or none of them could be generated.
            PersistenceError: if the query fails.
        """
        findings = self._approved()
        if not findings:
            raise ValidationError("no approved findings to export: approve findings first")
        plans, skipped = self._generate(findings)
        if not plans:
            raise ValidationError(f"none of the {len(findings)} approved findings could be remediated")
        now = self._clock.now()
        bundle = ScriptBundle(now, self._options.is_dry_run_default, plans, skipped, _savings(plans))
        renderer = self._renderers[script_format]
        filename = f"{self._options.filename_prefix}-{now:%Y%m%dT%H%M%SZ}.{script_format.value}"
        logger.info("script_exported", format=script_format.value, findings=len(plans), skipped=len(skipped))
        return RenderedScript(filename, renderer.media_type, renderer.render(bundle))

    def _approved(self) -> list[FindingView]:
        """All approved findings, read page by page."""
        findings: list[FindingView] = []
        with self._uow() as repositories:
            while True:
                page = repositories.findings.list_page(
                    FindingFilter(status=EXPORTED_STATUS), self._options.page_size, len(findings)
                )
                findings.extend(page.items)
                if not page.items or len(findings) >= page.total:
                    return findings

    def _generate(
        self, findings: Sequence[FindingView]
    ) -> tuple[tuple[RemediationPlan, ...], tuple[SkippedFinding, ...]]:
        plans: list[RemediationPlan] = []
        skipped: list[SkippedFinding] = []
        for finding in findings:
            try:
                plans.append(self._generators.for_finding(finding).generate(finding))
            except RemediationError as exc:  # per-item recovery: report in the script header, keep going
                logger.warning("remediation_skipped", finding_id=finding.id, error=type(exc).__name__)
                skipped.append(SkippedFinding(finding.id, str(exc)))
        return tuple(plans), tuple(skipped)


def _savings(plans: Iterable[RemediationPlan]) -> dict[str, Decimal]:
    totals: defaultdict[str, Decimal] = defaultdict(Decimal)
    for plan in plans:
        if plan.currency:
            totals[plan.currency] += plan.est_monthly_savings
    return dict(totals)
