"""Contract: `ApiClient` against the real FastAPI app, in-process (TestClient is an httpx2.Client)."""

from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.config.settings import Settings
from dashboard import presenters
from dashboard.api_client import ApiClient, ApiError, DataClient, RulesClient, SyncClient
from dashboard.config import RetrySettings
from tests.conftest import SAMPLE_DIR, SAMPLE_UPLOADS

NO_RETRY = RetrySettings(max_attempts=1, backoff_base_s=0.001, backoff_max_s=0.001)


@pytest.fixture
def api(client: TestClient, settings: Settings) -> ApiClient:
    return ApiClient(client, settings.api_v1_prefix, NO_RETRY, settings.http.actor_header)


@pytest.fixture
def data(client: TestClient, settings: Settings) -> DataClient:
    return DataClient(client, settings.api_v1_prefix, NO_RETRY)


def test_full_review_flow_through_the_dashboard_client(api: ApiClient, data: DataClient) -> None:
    for name, kind in SAMPLE_UPLOADS:
        report = data.upload(name, (SAMPLE_DIR / name).read_bytes(), None, None)  # kind and provider detected
        (row,) = presenters.import_rows([presenters.FileResult(name, report, None)], {}, {})
        assert (row["File"], row["Result"], report["upload"]["kind"]) == (name, "Imported", kind)
    assert data.list_uploads(2)["total"] == len(SAMPLE_UPLOADS)
    assert data.run_analysis()["findings_total"] == 13
    assert api.health()["status"] == "ok"

    with pytest.raises(ApiError) as nothing_approved:
        api.script("sh")
    assert nothing_approved.value.status == 422

    page = api.list_findings({"status": "open"}, 5, 0)
    assert (page["total"], len(page["items"])) == (13, 5)
    finding = next(item for item in page["items"] if item["resource_type"] == "disk")
    assert api.act(finding["id"], "approve", "dash-user", "checked")["finding"]["status"] == "approved"

    detail = api.get_finding(finding["id"])
    assert [(e["actor"], e["note"], e["to_status"]) for e in detail["audit"]] == [("dash-user", "checked", "approved")]
    assert api.remediation_plan(finding["id"])["steps"]
    summary = api.summary()
    assert summary["findings_by_status"]["approved"] == 1
    assert presenters.currency_kpis(summary["currencies"][0])
    assert api.script("sh").filename.endswith(".sh")

    with pytest.raises(ApiError) as conflict:
        api.act(finding["id"], "approve", "dash-user", None)
    assert conflict.value.status == 409


def _enum(openapi: dict[str, Any], name: str) -> set[str]:
    return set(openapi["components"]["schemas"][name]["enum"])


def test_dashboard_choices_match_the_api_enums(client: TestClient) -> None:
    openapi = client.get("/openapi.json").json()
    assert _enum(openapi, "Provider") == set(presenters.PROVIDERS)
    assert _enum(openapi, "UploadKind") == set(presenters.UPLOAD_KINDS)
    assert _enum(openapi, "FindingStatus") == set(presenters.STATUSES)
    assert _enum(openapi, "Confidence") == set(presenters.CONFIDENCES)
    assert _enum(openapi, "FindingAction") == set(presenters.ACTIONS)
    assert _enum(openapi, "ScriptFormat") == set(presenters.SCRIPT_FORMATS)


# TestClient ignores per-request timeouts (and warns); the real httpx2 client honours them.
@pytest.mark.filterwarnings("ignore:You should not use the 'timeout' argument")
def test_sync_contract_without_configured_sources(client: TestClient, settings: Settings) -> None:
    sync = SyncClient(client, settings.api_v1_prefix, NO_RETRY, httpx2.Timeout(5))
    assert sync.sync_sources() == {"sources": []}  # no SYNC__* setting → the dashboard hides the button
    with pytest.raises(ApiError) as caught:
        sync.sync(None, None)
    assert caught.value.status == 422
    assert "no sync sources are configured" in caught.value.message


def test_rules_and_dry_run_through_the_dashboard_clients(
    client: TestClient, settings: Settings, api: ApiClient, data: DataClient
) -> None:
    rules = RulesClient(client, settings.api_v1_prefix, NO_RETRY, settings.http.actor_header)
    saved = rules.save_rule("old_snapshot", True, {"max_age_days": 100_000}, "dash-user")
    assert (saved["params"][0]["value"], saved["updated_by"]) == (100_000.0, "dash-user")
    for name, _ in SAMPLE_UPLOADS:
        data.upload(name, (SAMPLE_DIR / name).read_bytes(), None, None)
    assert "old_snapshot" not in data.run_analysis()["findings_by_rule"]
    assert rules.reset_rule("old_snapshot")["updated_by"] is None
    assert [item["rule_id"] for item in rules.list_rules()["items"]][-1] == "old_snapshot"

    finding = api.list_findings({"rule_id": "unattached_disk"}, 1, 0)["items"][0]
    api.act(finding["id"], "approve", "dash-user", None)
    report = api.execute([finding["id"]], True, None, "dash-user")  # dry run only: nothing is executed
    assert report["runs"][0]["outcome"] == "dry_run"
    with pytest.raises(ApiError) as unconfirmed:
        api.execute([finding["id"]], False, None, "dash-user")
    assert unconfirmed.value.status == 422
