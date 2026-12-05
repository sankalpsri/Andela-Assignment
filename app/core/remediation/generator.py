"""One configurable generator: validate the resource ID, then render the step templates with quoted values."""

import re
import shlex
import string
from collections.abc import Callable, Mapping

import structlog

from app.core.enums import Confidence, Provider, ResourceType
from app.core.errors import RemediationError
from app.core.findings.models import FindingView
from app.core.remediation.config import BACKUP_NAME_PATTERN, GeneratorSpec, StepTemplate
from app.core.remediation.models import RemediationPlan, RemediationStep

logger = structlog.stdlib.get_logger(__name__)

# Ordering of confidences for `min_confidence` (an invariant of the enum, not a setting).
CONFIDENCE_RANK: Mapping[Confidence, int] = {Confidence.SUSPECTED: 0, Confidence.HIGH: 1}


def _render(template: str, variables: Mapping[str, str], quote: Callable[[str], str]) -> str:
    """Substitute quoted values. O(len(template))."""
    try:
        return string.Template(template).substitute({name: quote(value) for name, value in variables.items()})
    except KeyError as exc:
        raise RemediationError(f"no value for '{exc.args[0]}' (unknown or invalid region?)") from exc


class TemplateGenerator:
    """`RemediationGenerator` driven by a `GeneratorSpec` (8 instances cover AWS and Azure × 4 kinds)."""

    def __init__(
        self, spec: GeneratorSpec, backup_name_template: str, region_patterns: Mapping[Provider, re.Pattern[str]]
    ) -> None:
        self._spec = spec
        self._backup_name = string.Template(backup_name_template)
        self._region_pattern = region_patterns.get(spec.provider)

    @property
    def key(self) -> tuple[Provider, ResourceType]:
        """(provider, resource type)."""
        return self._spec.provider, self._spec.resource_type

    def generate(self, finding: FindingView) -> RemediationPlan:
        """Validate the ID, then render the steps that apply to the finding's confidence.

        Raises:
            RemediationError: if the resource ID doesn't match the kind's pattern or a value is missing.
        """
        variables = self._variables(finding)
        steps = tuple(
            self._step(template, variables) for template in self._spec.steps if _applies(template, finding.confidence)
        )
        return RemediationPlan(
            finding_id=finding.id,
            rule_id=finding.rule_id,
            provider=finding.provider,
            resource_type=finding.resource_type,
            resource_id=finding.resource_id,
            confidence=finding.confidence,
            est_monthly_savings=finding.est_monthly_savings,
            currency=finding.currency,
            steps=steps,
        )

    def _variables(self, finding: FindingView) -> dict[str, str]:
        match = self._spec.id_pattern.fullmatch(finding.resource_id)
        if match is None:
            logger.warning("remediation_id_rejected", finding_id=finding.id, kind="/".join(self.key))
            raise RemediationError(f"finding {finding.id}: resource ID is not a valid {'/'.join(self.key)} ID")
        backup_name = self._backup_name.safe_substitute(finding_id=finding.id)
        if not BACKUP_NAME_PATTERN.fullmatch(backup_name):
            raise RemediationError(f"finding {finding.id}: invalid backup name from backup_name_template")
        variables = {"resource_id": finding.resource_id, "finding_id": str(finding.id), "backup_name": backup_name}
        variables.update(self._region(finding.region))
        variables.update({name: value for name, value in match.groupdict().items() if value is not None})
        return variables

    def _region(self, region: str | None) -> dict[str, str]:
        pattern = self._region_pattern
        if region is None or pattern is None or not pattern.fullmatch(region):
            return {}
        return {"region": region}

    @staticmethod
    def _step(template: StepTemplate, variables: Mapping[str, str]) -> RemediationStep:
        return RemediationStep(
            title=template.title,
            cli=_render(template.cli, variables, shlex.quote),
            sdk=_render(template.sdk, variables, repr),
            is_destructive=template.destructive,
            is_commented=template.commented,
        )


def _applies(template: StepTemplate, confidence: Confidence) -> bool:
    """R4b: steps with `min_confidence` are omitted for weaker findings."""
    minimum = template.min_confidence
    return minimum is None or CONFIDENCE_RANK[confidence] >= CONFIDENCE_RANK[minimum]
