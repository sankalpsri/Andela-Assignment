"""Selects the reader for a file and the normalizer for its rows (no if/else on formats)."""

from collections.abc import Sequence
from pathlib import PurePath

from app.core.enums import Provider, UploadKind
from app.core.errors import ValidationError
from app.core.interfaces import Normalizer, RawRow, RecordReader


class ReaderRegistry:
    """Picks a reader by file extension."""

    def __init__(self, readers: Sequence[RecordReader]) -> None:
        self._readers = tuple(readers)

    def for_filename(self, filename: str) -> RecordReader:
        """The reader for this file.

        Raises:
            ValidationError: if no reader supports the file type.
        """
        reader = next((reader for reader in self._readers if reader.can_read(filename)), None)
        if reader is None:
            suffix = PurePath(filename).suffix
            raise ValidationError(f"unsupported file type '{suffix}'; upload CSV or JSON (optionally .gz)")
        return reader


class NormalizerRegistry:
    """Detects the export format from the first row's field signature."""

    def __init__(self, normalizers: Sequence[Normalizer]) -> None:
        self._normalizers = tuple(normalizers)

    def detect(self, kind: UploadKind, provider: Provider | None, sample: RawRow) -> Normalizer:
        """First normalizer of this kind whose signature matches and whose provider is compatible.

        Raises:
            ValidationError: if no format matches, or the match contradicts the given provider.
        """
        matches = [n for n in self._normalizers if n.kind is kind and n.can_handle(sample)]
        if not matches:
            raise ValidationError(f"no known {kind.value} format matches the file's columns")
        compatible = [n for n in matches if provider is None or n.provider in (None, provider)]
        if not compatible:
            found = matches[0]
            raise ValidationError(f"file looks like {found.name} ({found.provider}), not {provider}")
        return compatible[0]
