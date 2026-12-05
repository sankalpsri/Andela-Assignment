"""API tests for the liveness endpoint."""

from fastapi.testclient import TestClient

from app.config.settings import Settings


def test_health_returns_200_and_payload(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{settings.api_v1_prefix}/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "environment": "test",
    }
