"""Composition root: the only place where concrete implementations are constructed and wired."""

from dataclasses import dataclass

from app.config.settings import Settings
from app.core.interfaces import Clock
from app.core.time import SystemClock
from app.db.database import Database


@dataclass(frozen=True)
class Container:
    """Application-wide singletons, built once per process (or per test app)."""

    settings: Settings
    database: Database
    clock: Clock

    def close(self) -> None:
        """Release resources held by the container."""
        self.database.dispose()


def build_container(settings: Settings) -> Container:
    """Build and initialize all dependencies (creates database tables).

    Raises:
        PersistenceError: if the database schema cannot be created.
    """
    database = Database(settings)
    database.create_schema()
    return Container(settings=settings, database=database, clock=SystemClock())
