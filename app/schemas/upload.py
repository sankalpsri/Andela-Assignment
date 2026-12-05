"""Upload schemas."""

from datetime import datetime
from typing import Self

from pydantic import Field, model_validator

from app.core.enums import PROVIDER_REQUIRED_KINDS, Provider, UploadKind
from app.core.field_limits import LONG_LEN
from app.schemas.base import CreateModel, ReadModel


class UploadCreate(CreateModel):
    """Upload metadata. `provider` may be omitted for mixed-provider inventory/metrics files."""

    provider: Provider | None = None
    kind: UploadKind
    filename: str = Field(min_length=1, max_length=LONG_LEN)
    file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    row_count: int = Field(default=0, ge=0)
    rejected_rows: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _provider_required_for_single_provider_kinds(self) -> Self:
        if self.provider is None and self.kind in PROVIDER_REQUIRED_KINDS:
            raise ValueError(f"provider is required for {self.kind.value} uploads")
        return self


class UploadRead(ReadModel):
    """Upload as returned by the API."""

    id: int
    provider: Provider | None
    kind: UploadKind
    filename: str
    file_sha256: str
    row_count: int
    rejected_rows: int
    uploaded_at: datetime


class RejectedRowRead(ReadModel):
    """A rejected row: its number in the file and the reason."""

    row_number: int
    reason: str


class UploadReportRead(ReadModel):
    """Result of `POST /uploads`."""

    upload: UploadRead
    source_format: str
    accepted_rows: int
    skipped_rows: int
    rejected_rows: int
    rejected_samples: list[RejectedRowRead]
