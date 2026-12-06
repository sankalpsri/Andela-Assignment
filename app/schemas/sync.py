"""Cloud billing sync request and responses."""

from datetime import date
from typing import Annotated

from pydantic import Field

from app.core.enums import Provider
from app.core.field_limits import SHORT_LEN
from app.core.sync.models import FileStatus
from app.schemas.base import CreateModel, ReadModel

MAX_SOURCES_PER_REQUEST = 10  # far above the number of supported sources


class SyncRequest(CreateModel):
    """Optional narrowing of a sync: which sources, how many days back (bounded by `sync.max_lookback_days`)."""

    sources: list[Annotated[str, Field(min_length=1, max_length=SHORT_LEN)]] | None = Field(
        default=None, min_length=1, max_length=MAX_SOURCES_PER_REQUEST
    )
    lookback_days: int | None = Field(default=None, gt=0)


class SyncSourceRead(ReadModel):
    """A configured billing source."""

    name: str
    provider: Provider


class SyncSourcesRead(ReadModel):
    """Configured billing sources; empty when no sync setting is set (the dashboard then hides the button)."""

    sources: list[SyncSourceRead]


class SyncFileRead(ReadModel):
    """What happened to one fetched file."""

    name: str
    status: FileStatus
    accepted_rows: int
    error: str | None


class SyncSourceResultRead(ReadModel):
    """Result for one source; `error` is set when the source itself failed."""

    source: str
    provider: Provider
    files: list[SyncFileRead]
    error: str | None


class SyncWindowRead(ReadModel):
    """Days covered, inclusive."""

    start: date
    end: date


class SyncReportRead(ReadModel):
    """Result of one sync run."""

    window: SyncWindowRead
    sources: list[SyncSourceResultRead]
