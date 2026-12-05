"""Unit of work over `Database.session_scope` (commit on success, rollback + PersistenceError on failure)."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session

from app.db.database import Database


class SqlUnitOfWork[T]:
    """`UnitOfWork[T]` implementation: one SQLAlchemy session per call, repositories built from it."""

    def __init__(self, database: Database, repositories: Callable[[Session], T]) -> None:
        self._database = database
        self._repositories = repositories

    @contextmanager
    def __call__(self) -> Iterator[T]:
        """Open a transaction exposing the repositories."""
        with self._database.session_scope() as session:
            yield self._repositories(session)
