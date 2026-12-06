"""Remediation plan response, and command execution request and report."""

from decimal import Decimal
from typing import Annotated

from pydantic import Field

from app.core.enums import Confidence, ExecutionOutcome, Provider
from app.schemas.base import CreateModel, ReadModel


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


class ExecutionRequestCreate(CreateModel):
    """Which approved findings to execute (ADR 0004). A live run needs `confirm` set to the configured phrase."""

    finding_ids: list[Annotated[int, Field(gt=0)]] = Field(min_length=1)
    dry_run: bool
    confirm: str | None = Field(default=None, max_length=64)


class StepRunRead(ReadModel):
    """One command; `exit_code` is null when it did not run."""

    title: str
    command: str
    exit_code: int | None
    output: str


class FindingRunRead(ReadModel):
    """Outcome for one finding."""

    finding_id: int
    outcome: ExecutionOutcome
    message: str
    steps: list[StepRunRead]


class ExecutionReportRead(ReadModel):
    """Outcome for every requested finding."""

    is_dry_run: bool
    runs: list[FindingRunRead]
