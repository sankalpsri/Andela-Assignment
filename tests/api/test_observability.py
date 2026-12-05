"""Correlation IDs, problem responses and log redaction."""

import json
import logging

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config.logging import RedactSensitiveValues, get_logger
from app.config.settings import Settings
from app.core.errors import ConflictError, PersistenceError

HEADER = "X-Request-ID"


def test_generates_correlation_id_when_missing(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{settings.api_v1_prefix}/health")
    assert len(response.headers[HEADER]) == 32


def test_echoes_valid_inbound_correlation_id(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{settings.api_v1_prefix}/health", headers={HEADER: "req-123"})
    assert response.headers[HEADER] == "req-123"


def test_replaces_malformed_correlation_id(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{settings.api_v1_prefix}/health", headers={HEADER: "bad id\nwith newline"})
    assert response.headers[HEADER] != "bad id\nwith newline"


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [(ConflictError("duplicate upload"), 409, "duplicate upload"), (PersistenceError("db down: secret"), 503, None)],
)
def test_app_errors_map_to_problem_responses(
    settings: Settings, error: Exception, status: int, detail: str | None
) -> None:
    app = create_app(settings)
    router = APIRouter()

    @router.get("/boom")
    def boom() -> None:
        raise error

    app.include_router(router)
    with TestClient(app) as test_client:
        response = test_client.get("/boom")
    body = response.json()
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    assert body["status"] == status and body["correlation_id"] == response.headers[HEADER]
    assert body["detail"] == (detail or "Service Unavailable")  # 5xx never leaks internals


def test_unexpected_errors_return_500_without_details(settings: Settings) -> None:
    app = create_app(settings)
    router = APIRouter()

    @router.get("/crash")
    def crash() -> None:
        raise RuntimeError("internal path /etc/secret")

    app.include_router(router)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        response = test_client.get("/crash")
    assert response.status_code == 500 and "secret" not in response.text


def test_redaction_masks_sensitive_keys_recursively() -> None:
    redact = RedactSensitiveValues(("password", "token"), "***")
    out = redact(None, "info", {"event": "x", "db_password": "p", "nested": {"api_token": "t", "ok": 1}})
    assert out == {"event": "x", "db_password": "***", "nested": {"api_token": "***", "ok": 1}}


def test_logs_are_json_with_correlation_id(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    with TestClient(create_app(settings)) as client:  # built after capsys so logs go to the captured stdout
        capsys.readouterr()
        client.get(f"{settings.api_v1_prefix}/health", headers={HEADER: "trace-1"})
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    request_log = next(event for event in events if event["event"] == "http_request")
    assert request_log["correlation_id"] == "trace-1" and request_log["status"] == 200
    assert {"timestamp", "level", "logger", "duration_ms"} <= request_log.keys()


def test_stdlib_loggers_are_redacted_too(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    create_app(settings)
    capsys.readouterr()
    get_logger("t").info("connecting", database_url="postgresql://u:pw@h/db")
    logging.getLogger("plain").warning("plain stdlib message")
    out = capsys.readouterr().out
    assert "pw@h" not in out and '"database_url": "***"' in out and "plain stdlib message" in out
