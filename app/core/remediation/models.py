"""Generated remediation plans and scripts."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.core.enums import Confidence, Provider


@dataclass(frozen=True, slots=True)
class RemediationStep:
    """One rendered step (values already quoted)."""

    title: str
    cli: str
    sdk: str
    is_destructive: bool
    is_commented: bool


@dataclass(frozen=True, slots=True)
class RemediationPlan:
    """All steps for one finding, in order."""

    finding_id: int
    rule_id: str
    provider: Provider
    resource_type: str
    resource_id: str
    confidence: Confidence
    est_monthly_savings: Decimal
    currency: str | None
    steps: tuple[RemediationStep, ...]


@dataclass(frozen=True, slots=True)
class SkippedFinding:
    """An approved finding left out of a script, with the reason."""

    finding_id: int
    reason: str


@dataclass(frozen=True, slots=True)
class ScriptBundle:
    """Everything a script renderer needs."""

    generated_at: datetime
    is_dry_run_default: bool
    plans: tuple[RemediationPlan, ...]
    skipped: tuple[SkippedFinding, ...]
    savings_by_currency: Mapping[str, Decimal]


@dataclass(frozen=True, slots=True)
class RenderedScript:
    """A script ready to download."""

    filename: str
    media_type: str
    content: str
