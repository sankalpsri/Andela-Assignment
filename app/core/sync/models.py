"""Sync value objects."""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from app.core.enums import Provider, UploadKind


class FileStatus(StrEnum):
    """What happened to one fetched file."""

    INGESTED = "ingested"
    UNCHANGED = "unchanged"  # the same content was ingested before
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class SyncWindow:
    """Days to fetch, inclusive."""

    start: date
    end: date


@dataclass(frozen=True, slots=True)
class FetchedFile:
    """One export file downloaded from a billing source."""

    name: str
    content: bytes
    kind: UploadKind
    provider: Provider


@dataclass(frozen=True, slots=True)
class SourceInfo:
    """A configured billing source."""

    name: str
    provider: Provider


@dataclass(frozen=True, slots=True)
class FileOutcome:
    """Result of ingesting one fetched file."""

    name: str
    status: FileStatus
    accepted_rows: int
    error: str | None


@dataclass(frozen=True, slots=True)
class SourceOutcome:
    """Result of syncing one source; `error` is set when the source itself failed."""

    source: str
    provider: Provider
    files: tuple[FileOutcome, ...]
    error: str | None


@dataclass(frozen=True, slots=True)
class SyncReport:
    """Result of one sync run."""

    window: SyncWindow
    sources: tuple[SourceOutcome, ...]


@dataclass(frozen=True, slots=True)
class SyncLimits:
    """Configured look-back (days)."""

    lookback_days: int
    max_lookback_days: int
