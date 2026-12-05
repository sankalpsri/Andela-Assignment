"""Runs every enabled rule over the profiles of its resource types, isolating failures per resource."""

from collections.abc import Sequence

import structlog

from app.core.records import FindingRecord
from app.core.rules.base import Rule
from app.core.rules.models import EngineResult, RuleFailure
from app.core.rules.profile import AnalysisContext, ResourceProfile

logger = structlog.stdlib.get_logger(__name__)


class RuleEngine:
    """Evaluates rules; one failing resource or rule never aborts the run. O(Σ profiles per rule · strategies)."""

    def __init__(self, rules: Sequence[Rule]) -> None:
        self._rules = tuple(rules)

    def run(self, context: AnalysisContext) -> EngineResult:
        """Evaluate all rules over the context."""
        findings: list[FindingRecord] = []
        failures: list[RuleFailure] = []
        for rule in self._rules:
            for profile in context.of_types(rule.resource_types):
                self._evaluate(rule, profile, context, findings, failures)
        logger.info("rules_evaluated", rules=len(self._rules), findings=len(findings), failures=len(failures))
        return EngineResult(tuple(findings), tuple(failures))

    @staticmethod
    def _evaluate(
        rule: Rule,
        profile: ResourceProfile,
        context: AnalysisContext,
        findings: list[FindingRecord],
        failures: list[RuleFailure],
    ) -> None:
        try:
            finding = rule.evaluate(profile, context)
        except Exception as exc:  # reason: per-item boundary (AGENTS §6.2): log, record the failure, continue
            logger.error("rule_failed", rule_id=rule.rule_id, resource_id=profile.resource_id, exc_info=True)
            failures.append(RuleFailure(rule.rule_id, profile.resource_id, f"{type(exc).__name__}: {exc}"))
            return
        if finding is not None:
            findings.append(finding)
