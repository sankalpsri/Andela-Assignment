"""Portable column types: UTC datetimes, exact decimals, JSON and string-valued enums.

Each type behaves identically on SQLite and PostgreSQL; backend differences are expressed with
`with_variant`, never with runtime branching on the dialect.
"""

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, DateTime, Dialect, Enum, Numeric
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator, TypeEngine

MONEY_PRECISION = 20  # schema invariant: digits stored for monetary/quantity values
MONEY_SCALE = 10  # schema invariant: AWS CUR exposes up to 10 decimal places


class UTCDateTime(TypeDecorator[datetime]):
    """Timezone-aware UTC datetime. Rejects naive values; always returns tz-aware UTC."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        """Convert to UTC before storing; reject naive datetimes."""
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime is not allowed; use timezone-aware UTC")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        """Return a timezone-aware UTC datetime."""
        if value is None:
            return None
        # SQLite returns naive values (stored as UTC); Postgres returns aware values.
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class _SQLiteDecimal(TypeDecorator[Decimal]):
    """SQLite has no DECIMAL: bind as text into a NUMERIC-affinity column, re-quantize on read."""

    impl = Numeric(asdecimal=False)
    cache_ok = True

    def __init__(self, scale: int) -> None:
        super().__init__()
        self._quantum = Decimal(1).scaleb(-scale)

    def process_bind_param(self, value: Decimal | None, dialect: Dialect) -> str | None:
        """Bind the exact decimal as text."""
        return None if value is None else format(Decimal(value), "f")

    def process_result_value(self, value: Any, dialect: Dialect) -> Decimal | None:
        """Read the stored value back as a Decimal (None stays None)."""
        return None if value is None else Decimal(str(value)).quantize(self._quantum)


def decimal_type(precision: int = MONEY_PRECISION, scale: int = MONEY_SCALE) -> TypeEngine[Decimal]:
    """Exact decimal column: NUMERIC(precision, scale) everywhere, with a SQLite-safe variant."""
    return Numeric(precision, scale, asdecimal=True).with_variant(_SQLiteDecimal(scale), "sqlite")


def json_type() -> TypeEngine[Any]:
    """JSON column; JSONB on PostgreSQL."""
    return JSON().with_variant(JSONB(), "postgresql")


def enum_type[E: StrEnum](enum_cls: type[E]) -> Enum:
    """Store a StrEnum as VARCHAR + CHECK (portable; no native PG enum types to migrate)."""
    return Enum(
        enum_cls,
        name=enum_cls.__name__.lower(),
        native_enum=False,
        create_constraint=True,
        length=max(len(member.value) for member in enum_cls),
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )
