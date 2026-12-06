"""Finding schemas."""

from datetime import datetime
from decimal import Decimal

from pydantic import Field

from app.core.enums import Confidence, FindingAction, FindingStatus, Provider
from app.core.field_limits import CURRENCY_LEN, NOTE_LEN, RESOURCE_ID_LEN, SHORT_LEN
from app.schemas.audit_event import AuditEventRead
from app.schemas.base import CreateModel, ReadModel


class FindingCreate(CreateModel):
    """Finding produced by the rule engine."""

    rule_id: str = Field(min_length=1, max_length=SHORT_LEN)
    provider: Provider
    resource_id: str = Field(min_length=1, max_length=RESOURCE_ID_LEN)
    resource_type: str = Field(min_length=1, max_length=SHORT_LEN)
    region: str | None = Field(default=None, max_length=SHORT_LEN)
    currency: str | None = Field(default=None, min_length=CURRENCY_LEN, max_length=CURRENCY_LEN)
    est_monthly_savings: Decimal = Field(ge=0, max_digits=20, decimal_places=10)
    confidence: Confidence
    evidence: list[str] = Field(default_factory=list)
    status: FindingStatus = FindingStatus.OPEN


class FindingRead(ReadModel):
    """Finding as returned by the API."""

    id: int
    rule_id: str
    provider: Provider
    resource_id: str
    resource_type: str
    region: str | None
    currency: str | None
    est_monthly_savings: Decimal
    confidence: Confidence
    evidence: list[str]
    status: FindingStatus
    created_at: datetime
    updated_at: datetime
    allowed_actions: list[FindingAction] = Field(
        default_factory=list, description="Actions allowed from the current status (`findings.transitions`)"
    )


class FindingDetailRead(ReadModel):
    """A finding with its audit trail (oldest first)."""

    finding: FindingRead
    audit: list[AuditEventRead]


class FindingActionRequest(CreateModel):
    """Optional note for approve / ignore / reopen."""

    note: str | None = Field(default=None, max_length=NOTE_LEN)
