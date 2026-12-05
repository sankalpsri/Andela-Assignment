"""Audit event schemas."""

from datetime import datetime

from pydantic import Field

from app.core.field_limits import MEDIUM_LEN, NOTE_LEN, SHORT_LEN
from app.schemas.base import CreateModel, ReadModel


class AuditEventCreate(CreateModel):
    finding_id: int = Field(gt=0)
    action: str = Field(min_length=1, max_length=SHORT_LEN)
    note: str | None = Field(default=None, max_length=NOTE_LEN)
    actor: str = Field(min_length=1, max_length=MEDIUM_LEN)


class AuditEventRead(ReadModel):
    id: int
    finding_id: int
    action: str
    note: str | None
    actor: str
    at: datetime
