"""`/api/v1/sync`: sources list, manual run, validation and error mapping."""

import dataclasses
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.api.errors import status_for
from app.bootstrap import Container
from app.config.settings import Settings
from app.core.enums import Provider
from app.core.errors import ProviderError, ProviderTimeoutError
from app.core.sync.models import SyncLimits
from app.core.sync.service import SyncService
from tests.factories import FixedClock
from tests.sync_fakes import FakeSource, gzipped_sample


def _install(client: TestClient, *sources: FakeSource) -> None:
    """Swap the app's sync service for one over fake sources (same uploads service and database)."""
    container: Container = client.app.state.container  # type: ignore[attr-defined]  # Starlette app state
    limits = SyncLimits(lookback_days=35, max_lookback_days=400)
    sync = SyncService(list(sources), container.services.uploads, FixedClock(datetime(2026, 12, 6, tzinfo=UTC)), limits)
    services = dataclasses.replace(container.services, sync=sync)
    client.app.state.container = dataclasses.replace(container, services=services)  # type: ignore[attr-defined]


def _url(settings: Settings, path: str = "") -> str:
    return f"{settings.api_v1_prefix}/sync{path}"


def test_no_sources_by_default(client: TestClient, settings: Settings) -> None:
    assert client.get(_url(settings, "/sources")).json() == {"sources": []}
    response = client.post(_url(settings))
    assert response.status_code == 422
    assert "SYNC__AWS__BUCKET" in response.json()["detail"]


def test_sources_and_report(client: TestClient, settings: Settings) -> None:
    aws = FakeSource("aws_s3_cur", Provider.AWS, [("cur/aws_billing.csv.gz", gzipped_sample("aws_billing.csv"))])
    azure = FakeSource("azure_cost_details", Provider.AZURE, error=ProviderTimeoutError("report not ready"))
    _install(client, aws, azure)
    assert client.get(_url(settings, "/sources")).json() == {
        "sources": [{"name": "aws_s3_cur", "provider": "aws"}, {"name": "azure_cost_details", "provider": "azure"}]
    }
    response = client.post(_url(settings))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["window"] == {"start": "2026-11-01", "end": "2026-12-06"}
    aws_result, azure_result = body["sources"]
    assert [(f["name"], f["status"]) for f in aws_result["files"]] == [("cur/aws_billing.csv.gz", "ingested")]
    assert (azure_result["error"], azure_result["files"]) == ("report not ready", [])
    again = client.post(_url(settings), json={"sources": ["aws_s3_cur"], "lookback_days": 3}).json()
    assert again["window"]["start"] == "2026-12-03"
    assert [f["status"] for f in again["sources"][0]["files"]] == ["unchanged"]


@pytest.mark.parametrize(
    "body",
    [
        {"sources": ["gcp"]},
        {"lookback_days": 401},
        {"lookback_days": 0},
        {"sources": []},
        {"sources": [""]},
        {"unknown": 1},
    ],
)
def test_invalid_requests_are_422(client: TestClient, settings: Settings, body: dict[str, object]) -> None:
    _install(client, FakeSource("aws_s3_cur", Provider.AWS))
    assert client.post(_url(settings), json=body).status_code == 422


def test_provider_errors_map_to_gateway_statuses() -> None:
    assert status_for(ProviderError("x")) == 502
    assert status_for(ProviderTimeoutError("x")) == 504
