"""Unit of work over `Database.session_scope` (commit on success, rollback + PersistenceError on failure)."""

from collections.abc import Iterator
from contextlib import contextmanager

from app.core.interfaces import IngestionRepositories
from app.db.database import Database
from app.db.repositories import SqlIngestionRepositories


class SqlUnitOfWork:
    """`UnitOfWork` implementation: one SQLAlchemy session per call."""

    def __init__(self, database: Database) -> None:
        self._database = database

    @contextmanager
    def __call__(self) -> Iterator[IngestionRepositories]:
        """Open a transaction exposing the ingestion repositories."""
        with self._database.session_scope() as session:
            yield SqlIngestionRepositories(session)
