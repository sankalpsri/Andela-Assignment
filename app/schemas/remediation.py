"""Remediation plan response."""

from decimal import Decimal

from app.core.enums import Confidence, Provider
from app.schemas.base import ReadModel


class RemediationStepRead(ReadModel):
    """One generated step."""

    title: str
    cli: str
    sdk: str
    is_destructive: bool
    is_commented: bool


class RemediationPlanRead(ReadModel):
    """Generated steps for one finding (nothing is run)."""

    finding_id: int
    rule_id: str
    provider: Provider
    resource_type: str
    resource_id: str
    confidence: Confidence
    est_monthly_savings: Decimal
    currency: str | None
    steps: list[RemediationStepRead]
