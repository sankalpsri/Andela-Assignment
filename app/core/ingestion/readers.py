"""File readers: turn uploaded bytes into raw rows (dicts)."""

import csv
import gzip
import io
import json
import zlib
from collections.abc import Iterator, Mapping
from decimal import Decimal
from pathlib import PurePath
from typing import Any, BinaryIO

from app.core.errors import PayloadTooLargeError, ValidationError
from app.core.interfaces import RawRow, RecordReader

GZIP_SUFFIX = ".gz"
CSV_EXTENSIONS = frozenset({".csv"})
JSON_EXTENSIONS = frozenset({".json"})
TEXT_ENCODING = "utf-8-sig"  # tolerates a UTF-8 byte-order mark (Excel/Azure exports)


def _extension(filename: str) -> str:
    return PurePath(filename).suffix.lower()


class CsvReader:
    """Streams CSV rows as dicts keyed by the header row."""

    def can_read(self, filename: str) -> bool:
        """True for `.csv` files."""
        return _extension(filename) in CSV_EXTENSIONS

    def read(self, stream: BinaryIO) -> Iterator[RawRow]:
        """Yield rows lazily.

        Raises:
            ValidationError: on undecodable bytes or malformed CSV.
        """
        text = io.TextIOWrapper(stream, encoding=TEXT_ENCODING, newline="")
        try:
            yield from csv.DictReader(text)
        except (csv.Error, UnicodeDecodeError) as exc:
            raise ValidationError(f"malformed CSV: {exc}") from exc
        finally:
            text.detach()


class JsonReader:
    """Reads a JSON array of records, or an object wrapping one under a configured envelope key."""

    def __init__(self, envelopes: tuple[str, ...]) -> None:
        self._envelopes = envelopes

    def can_read(self, filename: str) -> bool:
        """True for `.json` files."""
        return _extension(filename) in JSON_EXTENSIONS

    def read(self, stream: BinaryIO) -> Iterator[RawRow]:
        """Yield the records (numbers parsed as exact decimals).

        Raises:
            ValidationError: on invalid JSON, an unknown envelope, or non-object records.
        """
        try:
            document = json.loads(stream.read().decode(TEXT_ENCODING), parse_float=Decimal)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValidationError(f"malformed JSON: {exc}") from exc
        for index, record in enumerate(self._records(document), start=1):
            if not isinstance(record, Mapping):
                raise ValidationError(f"record {index} is not a JSON object")
            yield record

    def _records(self, document: Any) -> list[Any]:
        if isinstance(document, list):
            return document
        wrapped = (document.get(key) for key in self._envelopes) if isinstance(document, Mapping) else iter(())
        records = next((value for value in wrapped if isinstance(value, list)), None)
        if records is None:
            raise ValidationError(f"JSON must be an array or an object with one of {list(self._envelopes)}")
        return records


class GzipReader:
    """Decompresses `<name>.gz` and delegates to the reader for `<name>` (e.g. `.csv.gz` → CSV).

    Decompression is capped at `max_bytes`, so a small compressed file cannot expand without limit.
    """

    def __init__(self, inner: RecordReader, max_bytes: int) -> None:
        self._inner = inner
        self._max_bytes = max_bytes

    def can_read(self, filename: str) -> bool:
        """True for `<name>.gz` when the inner reader reads `<name>`."""
        is_gzip = filename.lower().endswith(GZIP_SUFFIX)
        return is_gzip and self._inner.can_read(filename[: -len(GZIP_SUFFIX)])

    def read(self, stream: BinaryIO) -> Iterator[RawRow]:
        """Decompress (bounded) and yield the inner reader's rows.

        Raises:
            PayloadTooLargeError: if the content expands beyond the size limit.
            ValidationError: if the data is not valid gzip, or the inner reader rejects it.
        """
        try:
            with gzip.GzipFile(fileobj=stream, mode="rb") as archive:
                content = archive.read(self._max_bytes + 1)
        except (OSError, EOFError, zlib.error) as exc:
            raise ValidationError(f"malformed gzip: {exc}") from exc
        if len(content) > self._max_bytes:
            raise PayloadTooLargeError(f"decompressed file exceeds the {self._max_bytes} byte limit")
        yield from self._inner.read(io.BytesIO(content))
