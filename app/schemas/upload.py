"""Upload schemas."""

from datetime import datetime

from pydantic import Field

from app.core.enums import Provider, UploadKind
from app.core.field_limits import LONG_LEN
from app.schemas.base import CreateModel, ReadModel


class UploadCreate(CreateModel):
    provider: Provider
    kind: UploadKind
    filename: str = Field(min_length=1, max_length=LONG_LEN)
    file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    row_count: int = Field(default=0, ge=0)
    rejected_rows: int = Field(default=0, ge=0)


class UploadRead(ReadModel):
    id: int
    provider: Provider
    kind: UploadKind
    filename: str
    file_sha256: str
    row_count: int
    rejected_rows: int
    uploaded_at: datetime
