"""Ingestion use-case data (pure)."""

from dataclasses import dataclass
from datetime import datetime

from app.core.enums import Provider, UploadKind
from app.core.records import RejectedRow


@dataclass(frozen=True, slots=True)
class UploadRequest:
    """An uploaded file plus what the caller says it is."""

    filename: str
    content: bytes
    kind: UploadKind
    provider: Provider | None


@dataclass(frozen=True, slots=True)
class NewUpload:
    """Metadata of an upload about to be stored."""

    provider: Provider | None
    kind: UploadKind
    filename: str
    file_sha256: str


@dataclass(frozen=True, slots=True)
class UploadSummary:
    """A stored upload."""

    id: int
    provider: Provider | None
    kind: UploadKind
    filename: str
    file_sha256: str
    row_count: int
    rejected_rows: int
    uploaded_at: datetime


@dataclass(frozen=True, slots=True)
class UploadReport:
    """Result of ingesting one file."""

    upload: UploadSummary
    source_format: str
    accepted_rows: int
    skipped_rows: int
    rejected_rows: int
    rejected_samples: tuple[RejectedRow, ...]


@dataclass(frozen=True, slots=True)
class Page[T]:
    """One page of a list query."""

    items: tuple[T, ...]
    total: int
    limit: int
    offset: int
