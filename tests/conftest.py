"""Shared pytest fixtures."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config.settings import Settings


@pytest.fixture
def settings() -> Settings:
    """Test settings: isolated from any local .env file."""
    return Settings(_env_file=None, environment="test")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """HTTP client bound to a fresh app instance; closed after the test."""
    with TestClient(create_app(settings)) as test_client:
        yield test_client
