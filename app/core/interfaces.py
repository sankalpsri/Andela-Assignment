"""Extension points (ports) of the core. Implementations are wired in `app/bootstrap.py`.

Rule and evidence-strategy interfaces live next to their domain types in `app/core/rules/base.py`;
remediation-generator interfaces come with M5.
"""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Any, BinaryIO, Protocol

from app.core.enums import FindingStatus, Provider, UploadKind
from app.core.execution.models import CommandResult
from app.core.findings.models import FindingDetail, FindingFilter, FindingView, NewAuditEvent, SavingsGroup, SpendTotal
from app.core.ingestion.models import NewUpload, UploadSummary
from app.core.paging import Page
from app.core.records import FindingRecord, InventoryRecord, LineItemRecord, MetricRecord
from app.core.rules.overrides import RuleOverride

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
        """Yield raw rows.

        Raises:
            ValidationError: if the file is not well-formed for this format.
        """
        ...


class Normalizer(Protocol):
    """Maps raw rows of one export format to normalized records."""

    @property
    def name(self) -> str:
        """Format name (e.g. `aws_cur_legacy`)."""
        ...

    @property
    def kind(self) -> UploadKind:
        """The upload kind this normalizer produces records for."""
        ...

    @property
    def provider(self) -> Provider | None:
        """Fixed provider of the format, or None when rows carry their own provider."""
        ...

    def can_handle(self, sample: RawRow) -> bool:
        """Whether a sample row (its field signature) belongs to this export format."""
        ...

    def normalize(self, row: RawRow) -> NormalizedRecord | None:
        """Normalize one row; None for rows that are intentionally skipped (e.g. tax lines).

        Raises:
            ValidationError: if the row is malformed (the caller records it as rejected).
        """
        ...


class UploadRepository(Protocol):
    """Persistence of upload metadata."""

    def exists_with_hash(self, file_sha256: str) -> bool:
        """Whether a file with this content hash was already uploaded."""
        ...

    def create(self, upload: NewUpload) -> int:
        """Store a new upload and return its id."""
        ...

    def set_counts(self, upload_id: int, row_count: int, rejected_rows: int) -> None:
        """Record how many rows were accepted and rejected."""
        ...

    def get(self, upload_id: int) -> UploadSummary | None:
        """One upload, or None."""
        ...

    def list_page(self, limit: int, offset: int) -> Page[UploadSummary]:
        """Uploads, newest first."""
        ...


class RecordSink(Protocol):
    """Bulk upsert of normalized records of one kind."""

    def upsert(self, upload_id: int, records: Sequence[NormalizedRecord]) -> int:
        """Insert or update records (latest upload wins); return the number written."""
        ...


class IngestionRepositories(Protocol):
    """Repositories available inside one unit of work."""

    @property
    def uploads(self) -> UploadRepository:
        """Upload metadata repository."""
        ...

    def sink_for(self, kind: UploadKind) -> RecordSink:
        """The sink storing records of an upload kind."""
        ...


class AnalysisDataSource(Protocol):
    """Read access to everything ingested (streamed; the caller aggregates)."""

    def line_items(self) -> Iterator[LineItemRecord]:
        """All billing line items."""
        ...

    def inventory(self) -> Iterator[InventoryRecord]:
        """All inventory records."""
        ...

    def metrics(self) -> Iterator[MetricRecord]:
        """All utilization metrics."""
        ...


class FindingRepository(Protocol):
    """Persistence of findings produced by analysis."""

    def upsert(self, findings: Sequence[FindingRecord], now: datetime) -> int:
        """Insert new findings and refresh existing ones, keeping their status and creation time.

        Returns:
            The number of findings written.
        """
        ...


class AnalysisRepositories(Protocol):
    """Repositories available to analysis inside one unit of work."""

    @property
    def data(self) -> AnalysisDataSource:
        """Ingested data."""
        ...

    @property
    def findings(self) -> FindingRepository:
        """Findings store."""
        ...


class FindingStore(Protocol):
    """Reads and status changes of stored findings, and their append-only audit trail."""

    def get(self, finding_id: int) -> FindingDetail | None:
        """A finding with its audit trail, or None."""
        ...

    def list_page(self, filters: FindingFilter, limit: int, offset: int) -> Page[FindingView]:
        """Filtered findings, largest savings first."""
        ...

    def set_status(
        self, finding_id: int, allowed_from: frozenset[FindingStatus], to_status: FindingStatus, now: datetime
    ) -> bool:
        """Change the status only if it is still one of `allowed_from`; False when it was not."""
        ...

    def add_audit_event(self, event: NewAuditEvent) -> None:
        """Append an audit entry."""
        ...

    def savings_groups(self) -> list[SavingsGroup]:
        """Finding counts and savings grouped by currency, status, rule, provider and region."""
        ...


class SpendReader(Protocol):
    """Billed spend aggregates."""

    def spend_by_currency(self) -> list[SpendTotal]:
        """Total billed cost and billed period per currency."""
        ...


class WorkflowRepositories(Protocol):
    """Repositories available to the findings workflow and summary inside one unit of work."""

    @property
    def findings(self) -> FindingStore:
        """Findings and audit trail."""
        ...

    @property
    def spend(self) -> SpendReader:
        """Spend aggregates."""
        ...


class RuleOverrideStore(Protocol):
    """Saved rule customizations (one row per rule)."""

    def all(self) -> list[RuleOverride]:
        """Every saved override."""
        ...

    def save(self, override: RuleOverride) -> None:
        """Insert or replace the override of `override.rule_id`."""
        ...

    def delete(self, rule_id: str) -> None:
        """Remove the override of `rule_id` (no-op when there is none)."""
        ...


class CommandRunner(Protocol):
    """Runs one remediation command (ADR 0004). Implementations never use a shell."""

    def run(self, argv: Sequence[str]) -> CommandResult:
        """Run `argv` and return its exit code and (truncated) output.

        Raises:
            RemediationError: if the program is missing, cannot start, or times out.
        """
        ...


class UnitOfWork[T](Protocol):
    """Opens a transaction exposing repositories `T`: commit on success, roll back on any error."""

    def __call__(self) -> AbstractContextManager[T]:
        """Enter a transactional scope."""
        ...
