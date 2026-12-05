"""Shared pytest fixtures."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.bootstrap import Container, build_container, build_upload_service
from app.config.settings import Settings
from app.core.ingestion.service import UploadService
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


SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.fixture
def upload_service(settings: Settings, database: Database) -> UploadService:
    """Fully wired upload service on the temporary database."""
    return build_upload_service(settings, database)


SAMPLE_UPLOADS = [
    ("aws_billing.csv", "billing"),
    ("azure_billing.csv", "billing"),
    ("aws_inventory.json", "inventory"),
    ("azure_inventory.json", "inventory"),
    ("metrics.csv", "metrics"),
]


def upload_samples_and_analyze(client: TestClient, prefix: str, headers: dict[str, str] | None = None) -> None:
    """Upload every sample file through the API and run the analysis."""
    for name, kind in SAMPLE_UPLOADS:
        files = {"file": (name, (SAMPLE_DIR / name).read_bytes())}
        response = client.post(f"{prefix}/uploads", data={"kind": kind}, files=files, headers=headers)
        assert response.status_code == 201, response.text
    assert client.post(f"{prefix}/analysis/run", headers=headers).status_code == 200


@pytest.fixture
def analyzed_client(client: TestClient, settings: Settings) -> TestClient:
    """API client over a database holding the samples and their 13 findings."""
    upload_samples_and_analyze(client, settings.api_v1_prefix)
    return client


@pytest.fixture
def container(settings: Settings) -> Iterator[Container]:
    """A fully wired container on the temporary database; closed after the test."""
    built = build_container(settings)
    yield built
    built.close()
