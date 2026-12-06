"""Ports of the sync feature, implemented in `app/providers` and `app/core/ingestion`."""

from collections.abc import Iterator
from typing import Protocol

from app.core.enums import Provider
from app.core.ingestion.models import UploadReport, UploadRequest
from app.core.sync.models import FetchedFile, SyncWindow


class BillingSource(Protocol):
    """A cloud billing source that can fetch export files for a window."""

    @property
    def name(self) -> str:
        """Unique source name (e.g. `aws_s3_cur`)."""
        ...

    @property
    def provider(self) -> Provider:
        """Cloud the source belongs to."""
        ...

    def fetch(self, window: SyncWindow) -> Iterator[FetchedFile]:
        """Yield the export files for the window.

        Raises:
            ProviderError: if the cloud call fails (ProviderTimeoutError when it times out).
        """
        ...

    def close(self) -> None:
        """Release clients and connections."""
        ...


class Ingestor(Protocol):
    """Stores one file like an upload (implemented by `UploadService`)."""

    def ingest(self, request: UploadRequest) -> UploadReport:
        """Ingest the file.

        Raises:
            ConflictError: if the same content was ingested before.
            ValidationError: if the file is invalid (PayloadTooLargeError when too large).
            PersistenceError: if storing fails.
        """
        ...
