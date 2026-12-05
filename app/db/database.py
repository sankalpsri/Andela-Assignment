"""Engine/session lifecycle. Backend specifics are chosen from a dialect-profile map, not if/else."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config.logging import get_logger
from app.config.settings import Settings
from app.core.errors import PersistenceError
from app.db import models  # noqa: F401  (registers tables on Base.metadata)
from app.db.base import Base

logger = get_logger(__name__)

SQLITE_MEMORY_DATABASES = frozenset({"", ":memory:"})


def _noop_prepare(url: URL, settings: Settings) -> None:
    """Default: nothing to prepare before creating the engine."""


def _noop_configure(engine: Engine, settings: Settings) -> None:
    """Default: no engine event hooks."""


def _prepare_sqlite(url: URL, settings: Settings) -> None:
    """Ensure the directory of a file-based SQLite database exists."""
    if url.database is None or url.database in SQLITE_MEMORY_DATABASES:
        return
    Path(url.database).parent.mkdir(parents=True, exist_ok=True)


def _configure_sqlite(engine: Engine, settings: Settings) -> None:
    """Enable FK enforcement and the configured journal mode on every SQLite connection."""
    journal_mode = settings.sqlite_journal_mode

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection: Any, _record: Any) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute(f"PRAGMA journal_mode={journal_mode}")  # value constrained by a Literal
        finally:
            cursor.close()


@dataclass(frozen=True)
class DialectProfile:
    """Backend-specific engine setup."""

    connect_args: dict[str, Any] = field(default_factory=dict)
    prepare: Callable[[URL, Settings], None] = _noop_prepare
    configure: Callable[[Engine, Settings], None] = _noop_configure


_DEFAULT_PROFILE = DialectProfile()
_PROFILES: dict[str, DialectProfile] = {
    "sqlite": DialectProfile(
        connect_args={"check_same_thread": False},
        prepare=_prepare_sqlite,
        configure=_configure_sqlite,
    ),
}


class Database:
    """Owns the engine and session factory for one DATABASE_URL."""

    def __init__(self, settings: Settings) -> None:
        url = make_url(settings.database_url)
        profile = _PROFILES.get(url.get_backend_name(), _DEFAULT_PROFILE)
        profile.prepare(url, settings)
        self._engine = create_engine(
            url,
            echo=settings.database_echo,
            pool_pre_ping=settings.database_pool_pre_ping,
            connect_args=profile.connect_args,
        )
        profile.configure(self._engine, settings)
        self._session_factory = sessionmaker(bind=self._engine, expire_on_commit=False)
        logger.info("database_engine_created", backend=url.get_backend_name())  # never log the URL

    @property
    def engine(self) -> Engine:
        """The underlying SQLAlchemy engine."""
        return self._engine

    def create_schema(self) -> None:
        """Create all tables that do not exist yet (idempotent).

        Raises:
            PersistenceError: if the DDL cannot be executed.
        """
        try:
            Base.metadata.create_all(self._engine)
        except SQLAlchemyError as exc:
            logger.exception("database_schema_creation_failed")
            raise PersistenceError("could not create database schema") from exc
        logger.info("database_schema_ready", tables=len(Base.metadata.tables))

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        """Unit of work: commit on success, roll back on error, always close.

        Raises:
            PersistenceError: wrapping any SQLAlchemy error raised inside the block or on commit.
        """
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except SQLAlchemyError as exc:
            session.rollback()
            logger.exception("database_unit_of_work_failed")
            raise PersistenceError("database operation failed") from exc
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        """Release all pooled connections."""
        self._engine.dispose()
        logger.info("database_engine_disposed")
