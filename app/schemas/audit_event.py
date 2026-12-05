"""Audit event schemas."""

from datetime import datetime

from pydantic import Field

from app.core.enums import FindingStatus
from app.core.field_limits import MEDIUM_LEN, NOTE_LEN, SHORT_LEN
from app.schemas.base import CreateModel, ReadModel


class AuditEventCreate(CreateModel):
    """Audit event to store for a finding status change."""

    finding_id: int = Field(gt=0)
    action: str = Field(min_length=1, max_length=SHORT_LEN)
    from_status: FindingStatus
    to_status: FindingStatus
    note: str | None = Field(default=None, max_length=NOTE_LEN)
    actor: str = Field(min_length=1, max_length=MEDIUM_LEN)


class AuditEventRead(ReadModel):
    """Audit event as returned by the API."""

    id: int
    finding_id: int
    action: str
    from_status: FindingStatus
    to_status: FindingStatus
    note: str | None
    actor: str
    at: datetime
