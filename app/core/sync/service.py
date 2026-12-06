"""Sync use case: fetch from the configured billing sources and ingest each file."""

from collections.abc import Sequence
from datetime import timedelta

import structlog

from app.core.errors import CCOError, ConflictError, ProviderError, ValidationError
from app.core.ingestion.models import UploadRequest
from app.core.interfaces import Clock
from app.core.sync.base import BillingSource, Ingestor
from app.core.sync.models import (
    FetchedFile,
    FileOutcome,
    FileStatus,
    SourceInfo,
    SourceOutcome,
    SyncLimits,
    SyncReport,
    SyncWindow,
)

logger = structlog.stdlib.get_logger(__name__)


class SyncService:
    """Runs a manual sync (ADR 0003): one source or file failing never stops the others."""

    def __init__(self, sources: Sequence[BillingSource], ingestor: Ingestor, clock: Clock, limits: SyncLimits) -> None:
        self._sources = {source.name: source for source in sources}
        self._ingestor = ingestor
        self._clock = clock
        self._limits = limits

    def sources(self) -> list[SourceInfo]:
        """The configured sources (empty when no sync setting is set)."""
        return [SourceInfo(source.name, source.provider) for source in self._sources.values()]

    def run(self, source_names: Sequence[str] | None = None, lookback_days: int | None = None) -> SyncReport:
        """Fetch and ingest the selected sources (all configured ones by default).

        Raises:
            ValidationError: no source is configured, a name is unknown, or the look-back is out of range.
        """
        selected = self._select(source_names)
        window = self._window(lookback_days)
        logger.info("sync_started", sources=[source.name for source in selected], start=window.start, end=window.end)
        outcomes = tuple(self._sync(source, window) for source in selected)
        logger.info(
            "sync_completed",
            files=sum(len(outcome.files) for outcome in outcomes),
            failed_sources=sum(outcome.error is not None for outcome in outcomes),
        )
        return SyncReport(window, outcomes)

    def close(self) -> None:
        """Release every source's clients."""
        for source in self._sources.values():
            source.close()

    def _select(self, source_names: Sequence[str] | None) -> list[BillingSource]:
        if not self._sources:
            raise ValidationError("no sync sources are configured (set SYNC__AWS__BUCKET or SYNC__AZURE__SCOPE)")
        names = list(source_names) if source_names else list(self._sources)
        unknown = sorted(set(names) - set(self._sources))
        if unknown:
            raise ValidationError(f"unknown sync sources {unknown}; configured: {sorted(self._sources)}")
        return [self._sources[name] for name in dict.fromkeys(names)]

    def _window(self, lookback_days: int | None) -> SyncWindow:
        days = self._limits.lookback_days if lookback_days is None else lookback_days
        if not 1 <= days <= self._limits.max_lookback_days:
            raise ValidationError(f"lookback_days must be between 1 and {self._limits.max_lookback_days}")
        end = self._clock.now().date()
        return SyncWindow(end - timedelta(days=days), end)

    def _sync(self, source: BillingSource, window: SyncWindow) -> SourceOutcome:
        files: list[FileOutcome] = []
        try:
            files.extend(self._ingest(source.name, fetched) for fetched in source.fetch(window))
        except ProviderError as exc:  # recover: report on this source, the others still sync
            logger.error("sync_source_failed", source=source.name, error=type(exc).__name__, detail=str(exc))
            return SourceOutcome(source.name, source.provider, tuple(files), str(exc))
        return SourceOutcome(source.name, source.provider, tuple(files), None)

    def _ingest(self, source: str, fetched: FetchedFile) -> FileOutcome:
        request = UploadRequest(fetched.name, fetched.content, fetched.kind, fetched.provider)
        try:
            report = self._ingestor.ingest(request)
        except ConflictError:  # recover: already ingested, so a re-sync is idempotent
            return FileOutcome(fetched.name, FileStatus.UNCHANGED, 0, None)
        except CCOError as exc:  # recover: report the file, keep syncing the rest
            logger.warning("sync_file_failed", source=source, file=fetched.name, error=type(exc).__name__)
            return FileOutcome(fetched.name, FileStatus.FAILED, 0, str(exc))
        return FileOutcome(fetched.name, FileStatus.INGESTED, report.accepted_rows, None)
