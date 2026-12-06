"""Analysis use case: build profiles, run the rules and store the findings."""

import time
from collections import Counter, defaultdict

import structlog

from app.core.enums import Confidence
from app.core.interfaces import AnalysisRepositories, Clock, UnitOfWork
from app.core.rules.aggregator import UsageAggregator
from app.core.rules.engine import RuleEngineSource
from app.core.rules.models import AnalysisReport, EngineResult
from app.core.rules.profile import AnalysisContext

logger = structlog.stdlib.get_logger(__name__)
MS_PER_SECOND = 1000  # unit conversion


class AnalysisService:
    """Runs a full analysis in one transaction (re-runnable: findings are upserted)."""

    def __init__(
        self,
        unit_of_work: UnitOfWork[AnalysisRepositories],
        aggregator: UsageAggregator,
        engines: RuleEngineSource,
        clock: Clock,
    ) -> None:
        self._uow = unit_of_work
        self._aggregator = aggregator
        self._engines = engines
        self._clock = clock

    def run(self) -> AnalysisReport:
        """Analyze everything ingested so far.

        Raises:
            PersistenceError: if reading data or storing findings fails (nothing is stored).
            ValidationError: if a saved rule customization is no longer valid.
        """
        started = time.perf_counter()
        logger.info("analysis_started")
        engine = self._engines.build()  # picks up rule customizations saved since the last run
        with self._uow() as repositories:
            data = repositories.data
            context = self._aggregator.build(data.line_items(), data.inventory(), data.metrics())
            result = engine.run(context)
            repositories.findings.upsert(result.findings, self._clock.now())
        report = _report(context, result)
        logger.info(
            "analysis_completed",
            resources=report.resources_analyzed,
            findings=report.findings_total,
            failures=len(report.failures),
            duration_ms=round((time.perf_counter() - started) * MS_PER_SECOND),
        )
        return report


def _report(context: AnalysisContext, result: EngineResult) -> AnalysisReport:
    counts = Counter((finding.rule_id, finding.confidence) for finding in result.findings)
    by_rule: defaultdict[str, dict[Confidence, int]] = defaultdict(dict)
    for (rule_id, confidence), count in sorted(counts.items()):
        by_rule[rule_id][confidence] = count
    return AnalysisReport(
        reference_date=context.reference_date,
        resources_analyzed=len(context.profiles),
        findings_total=len(result.findings),
        findings_by_rule=dict(by_rule),
        failures=result.failures,
    )
