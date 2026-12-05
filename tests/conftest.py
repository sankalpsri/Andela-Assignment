"""Shared pytest fixtures."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config.settings import Settings
from app.db.database import Database


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Test settings: isolated from any local .env file, with a temporary SQLite database."""
    return Settings(
        _env_file=None,
        environment="test",
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
    )


@pytest.fixture
def database(settings: Settings) -> Iterator[Database]:
    """A temporary database with all tables created; disposed after the test."""
    db = Database(settings)
    db.create_schema()
    yield db
    db.dispose()


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """HTTP client bound to a fresh app instance (lifespan runs: tables are created)."""
    with TestClient(create_app(settings)) as test_client:
        yield test_client
