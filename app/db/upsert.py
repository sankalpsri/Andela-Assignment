"""Portable bulk upsert (INSERT ... ON CONFLICT DO UPDATE) chosen per dialect from a map."""

from collections.abc import Callable, Iterable, Sequence
from typing import Any

from sqlalchemy import Table
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.core.errors import ConfigurationError

type UpsertInsert = sqlite.Insert | postgresql.Insert
type Row = dict[str, Any]  # reason: column values of mixed types, keyed by column name

_UPSERT_INSERTS: dict[str, Callable[[Table], UpsertInsert]] = {
    "sqlite": sqlite.insert,
    "postgresql": postgresql.insert,
}


def bulk_upsert(
    session: Session, table: Table, rows: Iterable[Row], key_columns: Sequence[str], update_columns: Iterable[str]
) -> int:
    """Insert rows, or update `update_columns` where the key exists. Duplicate keys in `rows` keep the last row.

    Returns:
        The number of rows written.

    Raises:
        ConfigurationError: if the database dialect has no upsert support registered.
    """
    unique = list({tuple(row[column] for column in key_columns): row for row in rows}.values())
    if not unique:
        return 0
    statement = _insert_for(session)(table).values(unique)
    updates = {column: statement.excluded[column] for column in update_columns}
    session.execute(statement.on_conflict_do_update(index_elements=list(key_columns), set_=updates))
    return len(unique)


def _insert_for(session: Session) -> Callable[[Table], UpsertInsert]:
    dialect = session.get_bind().dialect.name
    insert = _UPSERT_INSERTS.get(dialect)
    if insert is None:
        raise ConfigurationError(f"bulk upsert is not supported for database dialect '{dialect}'")
    return insert
