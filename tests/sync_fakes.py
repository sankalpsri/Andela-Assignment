"""Fakes for the sync feature: an in-memory billing source and helpers to gzip sample files."""

import gzip
from collections.abc import Iterator, Sequence
from pathlib import Path

from app.core.enums import Provider, UploadKind
from app.core.errors import ProviderError
from app.core.sync.models import FetchedFile, SyncWindow

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def gzipped_sample(name: str) -> bytes:
    """A sample file, gzip-compressed with a fixed mtime (byte-reproducible)."""
    return gzip.compress((SAMPLE_DIR / name).read_bytes(), mtime=0)


class FakeSource:
    """Serves the given files, or raises `error` after serving them."""

    def __init__(
        self,
        name: str,
        provider: Provider,
        files: Sequence[tuple[str, bytes]] = (),
        error: ProviderError | None = None,
    ) -> None:
        self._name = name
        self._provider = provider
        self._files = list(files)
        self._error = error
        self.windows: list[SyncWindow] = []
        self.is_closed = False

    @property
    def name(self) -> str:
        return self._name

    @property
    def provider(self) -> Provider:
        return self._provider

    def fetch(self, window: SyncWindow) -> Iterator[FetchedFile]:
        self.windows.append(window)
        for file_name, content in self._files:
            yield FetchedFile(file_name, content, UploadKind.BILLING, self._provider)
        if self._error is not None:
            raise self._error

    def close(self) -> None:
        self.is_closed = True
