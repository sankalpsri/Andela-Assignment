"""HTTP contract of POST /api/v1/analysis/run."""

from fastapi.testclient import TestClient

from app.config.settings import Settings
from tests.conftest import SAMPLE_DIR


def _upload(client: TestClient, prefix: str, name: str, kind: str) -> None:
    response = client.post(
        f"{prefix}/uploads", data={"kind": kind}, files={"file": (name, (SAMPLE_DIR / name).read_bytes())}
    )
    assert response.status_code == 201


def test_run_on_samples(client: TestClient, settings: Settings) -> None:
    prefix = settings.api_v1_prefix
    for name, kind in [
        ("aws_billing.csv", "billing"),
        ("azure_billing.csv", "billing"),
        ("aws_inventory.json", "inventory"),
        ("azure_inventory.json", "inventory"),
        ("metrics.csv", "metrics"),
    ]:
        _upload(client, prefix, name, kind)
    response = client.post(f"{prefix}/analysis/run")
    body = response.json()
    assert response.status_code == 200
    assert body["reference_date"] == "2026-11-30" and body["findings_total"] == 13 and body["failures"] == []
    assert body["findings_by_rule"] == {
        "idle_public_ip": {"high": 2, "suspected": 1},
        "idle_vm": {"high": 3},
        "old_snapshot": {"suspected": 2},
        "unattached_disk": {"high": 5},
    }
    assert client.post(f"{prefix}/analysis/run").json()["findings_total"] == 13  # re-runnable


def test_run_on_empty_database(client: TestClient, settings: Settings) -> None:
    body = client.post(f"{settings.api_v1_prefix}/analysis/run").json()
    assert (body["resources_analyzed"], body["findings_total"], body["findings_by_rule"]) == (0, 0, {})
