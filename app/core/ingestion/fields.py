"""Field access on raw rows (dotted paths) and strict value parsing."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from app.core.errors import ValidationError
from app.core.ingestion.schema import ISO_FORMAT

MISSING: Final = object()
PATH_SEPARATOR = "."
_EMPTY_VALUES = (None, "")


def lookup(row: Any, path: str) -> Any:
    """Value at a dotted path (`a.b`, `list.0.key`), or MISSING if any step does not exist."""
    current = row
    for part in path.split(PATH_SEPARATOR):
        current = _step(current, part)
        if current is MISSING:
            return MISSING
    return current


def _step(node: Any, part: str) -> Any:
    if isinstance(node, Mapping):
        return node.get(part, MISSING)
    if isinstance(node, Sequence) and not isinstance(node, str) and part.isdigit():
        index = int(part)
        return node[index] if index < len(node) else MISSING
    return MISSING


def has_path(row: Any, path: str) -> bool:
    """Whether the path exists (its value may be empty)."""
    return lookup(row, path) is not MISSING


def first_value(row: Any, paths: Iterable[str]) -> Any | None:
    """First non-empty value among candidate paths, or None."""
    values = (lookup(row, path) for path in paths)
    return next((value for value in values if value is not MISSING and value not in _EMPTY_VALUES), None)


def parse_decimal(value: Any, field: str) -> Decimal:
    """Exact decimal from a string or number.

    Raises:
        ValidationError: if the value is not a finite number.
    """
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValidationError(f"{field}: not a number: {value!r}") from exc
    if not number.is_finite():
        raise ValidationError(f"{field}: not a finite number: {value!r}")
    return number


def parse_int(value: Any, field: str) -> int:
    """Integer from a string or number (e.g. "30", 30, "30.0").

    Raises:
        ValidationError: if the value is not an integral number.
    """
    number = parse_decimal(value, field)
    if number != number.to_integral_value():
        raise ValidationError(f"{field}: not an integer: {value!r}")
    return int(number)


def _parse_iso(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _strptime_parser(fmt: str) -> Callable[[str], datetime]:
    return lambda text: datetime.strptime(text, fmt)


_SPECIAL_PARSERS: dict[str, Callable[[str], datetime]] = {ISO_FORMAT: _parse_iso}


def parse_datetime(value: Any, formats: Iterable[str], field: str) -> datetime:
    """Timezone-aware UTC datetime using the first matching format; naive values are taken as UTC.

    Raises:
        ValidationError: if no format matches.
    """
    text = str(value).strip()
    for fmt in formats:
        parser = _SPECIAL_PARSERS.get(fmt) or _strptime_parser(fmt)
        try:
            parsed = parser(text)
        except ValueError:
            continue
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    raise ValidationError(f"{field}: unrecognized date {value!r}")
