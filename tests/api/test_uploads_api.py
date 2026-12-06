"""HTTP contract of /api/v1/uploads."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config.settings import Settings
from tests.conftest import SAMPLE_DIR

PROBLEM = "application/problem+json"


def _post(
    client: TestClient, prefix: str, name: str, kind: str, content: bytes | None = None, provider: str | None = None
) -> object:
    data = {"kind": kind, **({"provider": provider} if provider else {})}
    body = content if content is not None else (SAMPLE_DIR / name).read_bytes()
    return client.post(f"{prefix}/uploads", data=data, files={"file": (name, body)})


def test_upload_returns_report(client: TestClient, settings: Settings) -> None:
    response = _post(client, settings.api_v1_prefix, "aws_billing.csv", "billing")
    body = response.json()  # type: ignore[attr-defined]
    assert response.status_code == 201  # type: ignore[attr-defined]
    assert body["source_format"] == "aws_cur_legacy" and body["accepted_rows"] == 2405 and body["skipped_rows"] == 4
    assert body["upload"]["provider"] == "aws" and body["upload"]["row_count"] == 2405


def test_duplicate_upload_is_409_problem(client: TestClient, settings: Settings) -> None:
    _post(client, settings.api_v1_prefix, "metrics.csv", "metrics")
    response = _post(client, settings.api_v1_prefix, "metrics.csv", "metrics")
    assert response.status_code == 409 and response.headers["content-type"] == PROBLEM  # type: ignore[attr-defined]


def test_unknown_type_and_provider_mismatch_are_422(client: TestClient, settings: Settings) -> None:
    unknown = _post(client, settings.api_v1_prefix, "notes.txt", "billing", content=b"hello")
    mismatch = _post(client, settings.api_v1_prefix, "aws_billing.csv", "billing", provider="azure")
    assert unknown.status_code == 422 and "unsupported file type" in unknown.json()["detail"]  # type: ignore[attr-defined]
    assert mismatch.status_code == 422 and "looks like aws_cur_legacy" in mismatch.json()["detail"]  # type: ignore[attr-defined]


def test_oversized_upload_is_413(settings: Settings, tmp_path: Path) -> None:
    small = settings.model_copy(update={"ingestion": settings.ingestion.model_copy(update={"max_upload_mb": 1})})
    with TestClient(create_app(small)) as client:
        response = _post(client, small.api_v1_prefix, "big.csv", "metrics", content=b"x" * (1024 * 1024 + 10))
    assert response.status_code == 413  # type: ignore[attr-defined]


def test_list_get_and_pagination_limits(client: TestClient, settings: Settings) -> None:
    prefix = settings.api_v1_prefix
    _post(client, prefix, "metrics.csv", "metrics")
    _post(client, prefix, "azure_inventory.json", "inventory")
    page = client.get(f"{prefix}/uploads", params={"limit": 1}).json()
    assert page["total"] == 2 and len(page["items"]) == 1 and page["items"][0]["kind"] == "inventory"
    upload_id = page["items"][0]["id"]
    assert client.get(f"{prefix}/uploads/{upload_id}").json()["filename"] == "azure_inventory.json"
    assert client.get(f"{prefix}/uploads/9999").status_code == 404
    too_big = settings.pagination.max_limit + 1
    assert client.get(f"{prefix}/uploads", params={"limit": too_big}).status_code == 422


def test_missing_kind_is_422(client: TestClient, settings: Settings) -> None:
    response = client.post(f"{settings.api_v1_prefix}/uploads", files={"file": ("m.csv", b"a")})
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("aws_billing.csv", "billing"),
        ("aws_billing.json", "billing"),
        ("azure_billing.csv", "billing"),
        ("azure_billing.json", "billing"),
        ("aws_inventory.json", "inventory"),
        ("azure_inventory.json", "inventory"),
        ("metrics.csv", "metrics"),
    ],
)
def test_kind_is_detected_when_not_given(client: TestClient, settings: Settings, name: str, kind: str) -> None:
    files = {"file": (name, (SAMPLE_DIR / name).read_bytes())}
    response = client.post(f"{settings.api_v1_prefix}/uploads", files=files)
    assert response.status_code == 201, response.text
    assert response.json()["upload"]["kind"] == kind


def test_unknown_columns_without_kind_name_all_kinds(client: TestClient, settings: Settings) -> None:
    files = {"file": ("x.csv", b"foo,bar\n1,2\n")}
    response = client.post(f"{settings.api_v1_prefix}/uploads", files=files)
    assert response.status_code == 422
    assert "billing, inventory or metrics" in response.json()["detail"]
