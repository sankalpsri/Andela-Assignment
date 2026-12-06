"""Upload use cases: ingest a file, get and list uploads."""

import hashlib
import io
import itertools
from collections.abc import Iterable
from dataclasses import dataclass, field

import structlog

from app.core.errors import ConflictError, NotFoundError, PayloadTooLargeError, ValidationError
from app.core.field_limits import LONG_LEN
from app.core.ingestion.models import NewUpload, UploadReport, UploadRequest, UploadSummary
from app.core.ingestion.registry import NormalizerRegistry, ReaderRegistry
from app.core.interfaces import IngestionRepositories, NormalizedRecord, Normalizer, RawRow, RecordSink, UnitOfWork
from app.core.paging import Page
from app.core.records import RejectedRow

logger = structlog.stdlib.get_logger(__name__)  # core logs via structlog only (no app.config import)


@dataclass(frozen=True, slots=True)
class IngestionLimits:
    """Configured limits (from settings)."""

    max_upload_bytes: int
    chunk_size: int
    rejected_sample_size: int


@dataclass
class _Tally:
    """Accepted / skipped / rejected counters for one upload."""

    sample_size: int
    accepted: int = 0
    skipped: int = 0
    rejected: int = 0
    samples: list[RejectedRow] = field(default_factory=list)

    def normalize(self, normalizer: Normalizer, row_number: int, row: RawRow) -> NormalizedRecord | None:
        try:
            record = normalizer.normalize(row)
        except ValidationError as exc:
            self.rejected += 1
            if len(self.samples) < self.sample_size:
                self.samples.append(RejectedRow(row_number, str(exc)))
            return None
        self.accepted += record is not None
        self.skipped += record is None
        return record


class UploadService:
    """Ingests uploaded files atomically (one transaction per upload)."""

    def __init__(
        self,
        unit_of_work: UnitOfWork[IngestionRepositories],
        readers: ReaderRegistry,
        normalizers: NormalizerRegistry,
        limits: IngestionLimits,
    ) -> None:
        self._uow = unit_of_work
        self._readers = readers
        self._normalizers = normalizers
        self._limits = limits

    def ingest(self, request: UploadRequest) -> UploadReport:
        """Detect the file's format, normalize its rows and store them.

        Raises:
            PayloadTooLargeError: if the file exceeds the size limit.
            ValidationError: unsupported/malformed/empty file, or provider mismatch.
            ConflictError: if the same file content was uploaded before.
            PersistenceError: if storing fails (nothing is kept).
        """
        self._validate(request)
        rows = enumerate(self._readers.for_filename(request.filename).read(io.BytesIO(request.content)), start=1)
        first = next(rows, None)
        if first is None:
            raise ValidationError("file contains no records")
        normalizer = self._normalizers.detect(request.kind, request.provider, first[1])
        file_sha256 = hashlib.sha256(request.content).hexdigest()
        tally = _Tally(self._limits.rejected_sample_size)
        with self._uow() as repos:
            if repos.uploads.exists_with_hash(file_sha256):
                raise ConflictError(f"this file was already uploaded (sha256 {file_sha256[:12]}…)")
            kind = request.kind or normalizer.kind
            upload = NewUpload(request.provider or normalizer.provider, kind, request.filename, file_sha256)
            upload_id = repos.uploads.create(upload)
            self._store(itertools.chain([first], rows), normalizer, repos.sink_for(kind), upload_id, tally)
            repos.uploads.set_counts(upload_id, tally.accepted, tally.rejected)
            summary = self._require(repos.uploads.get(upload_id), upload_id)
        logger.info(
            "upload_ingested",
            upload_id=upload_id,
            source_format=normalizer.name,
            accepted=tally.accepted,
            skipped=tally.skipped,
            rejected=tally.rejected,
        )
        return UploadReport(
            summary, normalizer.name, tally.accepted, tally.skipped, tally.rejected, tuple(tally.samples)
        )

    def get(self, upload_id: int) -> UploadSummary:
        """One upload.

        Raises:
            NotFoundError: if it does not exist.
        """
        with self._uow() as repos:
            return self._require(repos.uploads.get(upload_id), upload_id)

    def list_page(self, limit: int, offset: int) -> Page[UploadSummary]:
        """Uploads, newest first."""
        with self._uow() as repos:
            return repos.uploads.list_page(limit, offset)

    # --- helpers ---------------------------------------------------------------------------------
    def _validate(self, request: UploadRequest) -> None:
        if len(request.content) > self._limits.max_upload_bytes:
            raise PayloadTooLargeError(f"file exceeds the {self._limits.max_upload_bytes} byte limit")
        if not request.filename or len(request.filename) > LONG_LEN:
            raise ValidationError(f"filename must be 1-{LONG_LEN} characters")

    def _store(
        self,
        rows: Iterable[tuple[int, RawRow]],
        normalizer: Normalizer,
        sink: RecordSink,
        upload_id: int,
        tally: _Tally,
    ) -> None:
        for batch in itertools.batched(rows, self._limits.chunk_size, strict=False):
            records = [r for r in (tally.normalize(normalizer, n, row) for n, row in batch) if r is not None]
            sink.upsert(upload_id, records)

    @staticmethod
    def _require(summary: UploadSummary | None, upload_id: int) -> UploadSummary:
        if summary is None:
            raise NotFoundError(f"upload {upload_id} not found")
        return summary
