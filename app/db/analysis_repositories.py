"""SQLAlchemy implementations of the analysis ports (data source and findings)."""

import itertools
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict, fields
from datetime import datetime

from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from app.core.enums import FindingStatus
from app.core.interfaces import AnalysisDataSource, FindingRepository
from app.core.records import FindingRecord, InventoryRecord, LineItemRecord, MetricRecord
from app.db.base import Base
from app.db.models import Finding, InventoryItem, LineItem, Metric
from app.db.upsert import Row, bulk_upsert

FINDING_KEY = ("rule_id", "provider", "resource_id")  # findings unique constraint
# Refreshed on re-analysis; status and created_at are kept (human decisions survive re-runs).
FINDING_UPDATES = ("resource_type", "region", "currency", "confidence", "est_monthly_savings", "evidence", "updated_at")


def _field_names(record_type: type[LineItemRecord] | type[InventoryRecord] | type[MetricRecord]) -> tuple[str, ...]:
    return tuple(field.name for field in fields(record_type))


class SqlAnalysisDataSource:
    """Streams stored rows as core records (column selects, `yield_per` chunks)."""

    def __init__(self, session: Session, chunk_size: int) -> None:
        self._session = session
        self._chunk_size = chunk_size

    def line_items(self) -> Iterator[LineItemRecord]:
        """All line items."""
        return self._stream(LineItem, LineItemRecord, _field_names(LineItemRecord))

    def inventory(self) -> Iterator[InventoryRecord]:
        """All inventory records."""
        return self._stream(InventoryItem, InventoryRecord, _field_names(InventoryRecord))

    def metrics(self) -> Iterator[MetricRecord]:
        """All metrics."""
        return self._stream(Metric, MetricRecord, _field_names(MetricRecord))

    def _stream[R](self, model: type[Base], factory: Callable[..., R], names: tuple[str, ...]) -> Iterator[R]:
        statement = select(*(getattr(model, name) for name in names)).execution_options(yield_per=self._chunk_size)
        for row in self._session.execute(statement).mappings():
            yield factory(**row)


class SqlFindingRepository:
    """`FindingRepository` backed by the `findings` table (upsert on its unique key)."""

    def __init__(self, session: Session, chunk_size: int) -> None:
        self._session = session
        self._chunk_size = chunk_size
        self._table: Table = Finding.__table__  # type: ignore[assignment]

    def upsert(self, findings: Sequence[FindingRecord], now: datetime) -> int:
        """Insert new findings as open; refresh existing ones without touching status or created_at.

        Raises:
            ConfigurationError: if the database dialect has no upsert support registered.
        """
        rows = (_finding_row(finding, now) for finding in findings)
        return sum(
            bulk_upsert(self._session, self._table, batch, FINDING_KEY, FINDING_UPDATES)
            for batch in itertools.batched(rows, self._chunk_size, strict=False)
        )


def _finding_row(finding: FindingRecord, now: datetime) -> Row:
    values = asdict(finding)
    values.update(evidence=list(finding.evidence), status=FindingStatus.OPEN, created_at=now, updated_at=now)
    return values


class SqlAnalysisRepositories:
    """Analysis repositories sharing one session (one transaction)."""

    def __init__(self, session: Session, chunk_size: int) -> None:
        self._data = SqlAnalysisDataSource(session, chunk_size)
        self._findings = SqlFindingRepository(session, chunk_size)

    @property
    def data(self) -> AnalysisDataSource:
        """Ingested data."""
        return self._data

    @property
    def findings(self) -> FindingRepository:
        """Findings store."""
        return self._findings
