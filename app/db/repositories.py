"""SQLAlchemy implementations of the core ingestion ports."""

from collections.abc import Callable, Sequence
from dataclasses import asdict
from typing import Any

from sqlalchemy import Table, func, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.core.enums import UploadKind
from app.core.errors import ConfigurationError
from app.core.ingestion.models import NewUpload, Page, UploadSummary
from app.core.interfaces import NormalizedRecord, RecordSink, UploadRepository
from app.db.base import Base
from app.db.models import InventoryItem, LineItem, Metric, Upload

# Dialects with INSERT ... ON CONFLICT DO UPDATE support (portable upsert without if/else).
type UpsertInsert = sqlite.Insert | postgresql.Insert
_UPSERT_INSERTS: dict[str, Callable[[Table], UpsertInsert]] = {
    "sqlite": sqlite.insert,
    "postgresql": postgresql.insert,
}


def _to_summary(upload: Upload) -> UploadSummary:
    return UploadSummary(
        id=upload.id,
        provider=upload.provider,
        kind=upload.kind,
        filename=upload.filename,
        file_sha256=upload.file_sha256,
        row_count=upload.row_count,
        rejected_rows=upload.rejected_rows,
        uploaded_at=upload.uploaded_at,
    )


class SqlUploadRepository:
    """`UploadRepository` backed by the `uploads` table."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def exists_with_hash(self, file_sha256: str) -> bool:
        """Whether this content hash is already stored."""
        return self._session.scalar(select(Upload.id).where(Upload.file_sha256 == file_sha256).limit(1)) is not None

    def create(self, upload: NewUpload) -> int:
        """Insert the upload row and return its id."""
        row = Upload(**asdict(upload))
        self._session.add(row)
        self._session.flush()
        return row.id

    def set_counts(self, upload_id: int, row_count: int, rejected_rows: int) -> None:
        """Update accepted/rejected counters."""
        statement = (
            update(Upload).where(Upload.id == upload_id).values(row_count=row_count, rejected_rows=rejected_rows)
        )
        self._session.execute(statement)

    def get(self, upload_id: int) -> UploadSummary | None:
        """One upload or None."""
        upload = self._session.get(Upload, upload_id, populate_existing=True)
        return None if upload is None else _to_summary(upload)

    def list_page(self, limit: int, offset: int) -> Page[UploadSummary]:
        """Newest first. O(limit) rows read plus one COUNT."""
        total = self._session.scalar(select(func.count()).select_from(Upload)) or 0
        rows = self._session.scalars(select(Upload).order_by(Upload.id.desc()).limit(limit).offset(offset))
        return Page(tuple(_to_summary(row) for row in rows), total, limit, offset)


class SqlRecordSink:
    """Bulk upsert of normalized records into one table, keyed by its natural/primary key."""

    def __init__(self, session: Session, model: type[Base], key_columns: tuple[str, ...]) -> None:
        self._session = session
        self._table: Table = model.__table__  # type: ignore[assignment]
        self._keys = key_columns

    def upsert(self, upload_id: int, records: Sequence[NormalizedRecord]) -> int:
        """Insert or update (latest upload wins, R6). Duplicate keys inside the batch keep the last row.

        Raises:
            ConfigurationError: if the database dialect has no upsert support registered.
        """
        if not records:
            return 0
        rows = list({self._key(row): row for row in ({**asdict(r), "upload_id": upload_id} for r in records)}.values())
        statement = self._insert()(self._table).values(rows)
        updates = {column: statement.excluded[column] for column in rows[0] if column not in self._keys}
        self._session.execute(statement.on_conflict_do_update(index_elements=list(self._keys), set_=updates))
        return len(rows)

    def _key(self, row: dict[str, Any]) -> tuple[Any, ...]:
        return tuple(row[column] for column in self._keys)

    def _insert(self) -> Callable[[Table], UpsertInsert]:
        dialect = self._session.get_bind().dialect.name
        insert = _UPSERT_INSERTS.get(dialect)
        if insert is None:
            raise ConfigurationError(f"bulk upsert is not supported for database dialect '{dialect}'")
        return insert


LINE_ITEM_KEY = ("provider", "resource_id", "usage_type", "charge_period_start")  # uq_line_items_natural_key
RESOURCE_KEY = ("provider", "resource_id")  # inventory / metrics primary key

_SINK_TABLES: dict[UploadKind, tuple[type[Base], tuple[str, ...]]] = {
    UploadKind.BILLING: (LineItem, LINE_ITEM_KEY),
    UploadKind.INVENTORY: (InventoryItem, RESOURCE_KEY),
    UploadKind.METRICS: (Metric, RESOURCE_KEY),
}


class SqlIngestionRepositories:
    """Repositories sharing one session (one transaction)."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._uploads = SqlUploadRepository(session)

    @property
    def uploads(self) -> UploadRepository:
        """Upload metadata repository."""
        return self._uploads

    def sink_for(self, kind: UploadKind) -> RecordSink:
        """Sink for the records of an upload kind."""
        model, keys = _SINK_TABLES[kind]
        return SqlRecordSink(self._session, model, keys)
