"""Persistence edge cases: schema creation failure, unsupported upsert dialect."""

from types import SimpleNamespace
from typing import Any, cast

import pytest
from sqlalchemy import Table
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.errors import ConfigurationError, PersistenceError
from app.db.base import Base
from app.db.database import Database
from app.db.models import Metric
from app.db.upsert import bulk_upsert

METRICS = cast(Table, Metric.__table__)
KEY = ["provider", "resource_id"]


def _session(dialect: str) -> Session:
    """A stand-in session that only answers `get_bind().dialect.name`."""
    return cast(Session, SimpleNamespace(get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name=dialect))))


def test_schema_creation_failure_is_a_persistence_error(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_args: Any, **_kwargs: Any) -> None:  # reason: mirrors create_all's signature
        raise OperationalError("CREATE TABLE", {}, Exception("disk full"))

    monkeypatch.setattr(Base.metadata, "create_all", fail)
    with pytest.raises(PersistenceError, match="schema") as caught:
        database.create_schema()
    assert isinstance(caught.value.__cause__, OperationalError)


def test_upsert_on_an_unsupported_dialect_is_a_configuration_error() -> None:
    with pytest.raises(ConfigurationError, match="mysql"):
        bulk_upsert(_session("mysql"), METRICS, [{"provider": "aws", "resource_id": "i-1"}], KEY, [])


def test_upsert_of_nothing_writes_nothing() -> None:
    assert bulk_upsert(_session("never-asked"), METRICS, [], KEY, []) == 0
