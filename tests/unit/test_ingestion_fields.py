"""Dotted-path access and strict value parsing."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.core.errors import ValidationError
from app.core.ingestion.fields import MISSING, first_value, has_path, lookup, parse_datetime, parse_decimal, parse_int

ROW = {"a": {"b": [{"c": "x"}]}, "empty": "", "none": None, "n": "5"}


def test_lookup_walks_objects_and_lists() -> None:
    assert lookup(ROW, "a.b.0.c") == "x"
    assert lookup(ROW, "a.b.1.c") is MISSING and lookup(ROW, "a.z") is MISSING and lookup(ROW, "n.x") is MISSING


def test_has_path_is_true_for_empty_values() -> None:
    assert has_path(ROW, "empty") and has_path(ROW, "none") and not has_path(ROW, "nope")


def test_first_value_skips_missing_and_empty() -> None:
    assert first_value(ROW, ["nope", "empty", "none", "n"]) == "5"
    assert first_value(ROW, ["empty"]) is None


@pytest.mark.parametrize(
    ("value", "formats", "expected"),
    [
        ("2026-08-03T00:00:00Z", ["iso"], datetime(2026, 8, 3, tzinfo=UTC)),
        ("2026-08-03T00:00:00.0000000Z", ["iso"], datetime(2026, 8, 3, tzinfo=UTC)),
        ("08/03/2026", ["%m/%d/%Y", "iso"], datetime(2026, 8, 3, tzinfo=UTC)),
        ("2026-08-03T05:30:00+05:30", ["iso"], datetime(2026, 8, 3, tzinfo=UTC)),
    ],
)
def test_parse_datetime_returns_utc(value: str, formats: list[str], expected: datetime) -> None:
    parsed = parse_datetime(value, formats, "d")
    assert parsed == expected and parsed.tzinfo is UTC


def test_parse_datetime_rejects_unknown_format() -> None:
    with pytest.raises(ValidationError, match="unrecognized date"):
        parse_datetime("03.08.2026", ["iso", "%m/%d/%Y"], "d")


def test_parse_decimal_is_exact_and_strict() -> None:
    assert parse_decimal("0.1234567891", "c") == Decimal("0.1234567891")
    for bad in ("abc", "NaN", "Infinity"):
        with pytest.raises(ValidationError):
            parse_decimal(bad, "c")


def test_parse_int() -> None:
    assert parse_int("30", "p") == 30 and parse_int(Decimal("30.0"), "p") == 30
    with pytest.raises(ValidationError, match="not an integer"):
        parse_int("1.5", "p")
