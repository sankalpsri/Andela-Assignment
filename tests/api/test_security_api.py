"""API key on the versioned routes."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.main import create_app
from app.config.settings import Settings

KEY = "test-key-123"


@pytest.fixture
def secured(settings: Settings) -> Iterator[tuple[TestClient, Settings]]:
    security = settings.security.model_copy(update={"api_key": SecretStr(KEY)})
    secured_settings = settings.model_copy(update={"security": security})
    with TestClient(create_app(secured_settings)) as client:
        yield client, secured_settings


@pytest.mark.parametrize("path", ["/uploads", "/findings", "/summary", "/sync/sources"])
def test_key_is_required(secured: tuple[TestClient, Settings], path: str) -> None:
    client, settings = secured
    url = settings.api_v1_prefix + path
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get(url, headers={"X-API-Key": KEY}).status_code == 200


def test_post_routes_are_protected_and_health_is_open(secured: tuple[TestClient, Settings]) -> None:
    client, settings = secured
    prefix = settings.api_v1_prefix
    response = client.post(f"{prefix}/analysis/run")
    assert response.status_code == 401 and response.headers["content-type"] == "application/problem+json"
    assert KEY not in response.text
    assert client.post(f"{prefix}/analysis/run", headers={"X-API-Key": KEY}).status_code == 200
    assert client.get(f"{prefix}/health").status_code == 200
