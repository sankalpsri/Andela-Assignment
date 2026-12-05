"""Extension points (ports) of the core. Implementations are registered in `app/bootstrap.py`.

Only interfaces needed by the current and next milestone are declared here (YAGNI):
rule/evidence and remediation-generator interfaces are added with M3 and M5, next to their domain types.
"""

from collections.abc import Iterator, Mapping
from datetime import datetime
from typing import Any, BinaryIO, Protocol

from app.core.enums import UploadKind
from app.core.records import InventoryRecord, LineItemRecord, MetricRecord

type RawRow = Mapping[str, Any]
type NormalizedRecord = LineItemRecord | InventoryRecord | MetricRecord


class Clock(Protocol):
    """Source of the current time (injected so tests are deterministic)."""

    def now(self) -> datetime:
        """Current timezone-aware UTC time."""
        ...


class RecordReader(Protocol):
    """Turns an uploaded file (CSV, JSON, ...) into raw rows."""

    def can_read(self, filename: str) -> bool:
        """Whether this reader handles the file (by extension)."""
        ...

    def read(self, stream: BinaryIO) -> Iterator[RawRow]:
        """Yield raw rows lazily (streaming; never loads the whole file).

        Raises:
            ValidationError: if the file is not well-formed for this format.
        """
        ...


class Normalizer(Protocol):
    """Maps raw rows of one provider/export format to normalized records."""

    @property
    def kind(self) -> UploadKind:
        """The upload kind this normalizer produces records for."""
        ...

    def can_handle(self, sample: RawRow) -> bool:
        """Whether a sample row (header signature) belongs to this export format."""
        ...

    def normalize(self, row: RawRow) -> NormalizedRecord | None:
        """Normalize one row; return None for rows that are intentionally skipped (e.g. tax lines).

        Raises:
            ValidationError: if the row is malformed (the caller records it as rejected).
        """
        ...
