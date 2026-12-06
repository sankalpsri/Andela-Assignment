"""HTTP contract of /api/v1/findings and /api/v1/summary."""

from fastapi.testclient import TestClient

from app.config.settings import Settings

ACTOR = {"X-Actor": "alice@example.com"}
PROBLEM = "application/problem+json"


def _ids(client: TestClient, prefix: str, **params: str | int) -> list[int]:
    return [item["id"] for item in client.get(f"{prefix}/findings", params=params).json()["items"]]


def test_list_and_filters(analyzed_client: TestClient, settings: Settings) -> None:
    prefix = settings.api_v1_prefix
    page = analyzed_client.get(f"{prefix}/findings", params={"limit": 5}).json()
    assert page["total"] == 13 and len(page["items"]) == 5 and page["items"][0]["currency"] == "USD"
    assert len(_ids(analyzed_client, prefix, rule_id="old_snapshot")) == 2
    assert len(_ids(analyzed_client, prefix, provider="azure", confidence="high")) == 3
    assert analyzed_client.get(f"{prefix}/findings", params={"status": "bogus"}).status_code == 422
    assert analyzed_client.get(f"{prefix}/findings", params={"min_savings": -1}).status_code == 422
    assert analyzed_client.get(f"{prefix}/findings", params={"limit": 10_000}).status_code == 422


def test_detail_and_actions(analyzed_client: TestClient, settings: Settings) -> None:
    prefix = settings.api_v1_prefix
    finding_id = _ids(analyzed_client, prefix, rule_id="idle_vm")[0]
    detail = analyzed_client.get(f"{prefix}/findings/{finding_id}").json()
    assert detail["finding"]["status"] == "open" and detail["audit"] == [] and detail["finding"]["evidence"]
    assert detail["finding"]["allowed_actions"] == ["approve", "ignore"]
    listed = analyzed_client.get(f"{prefix}/findings", params={"rule_id": "idle_vm"}).json()["items"]
    assert all(item["allowed_actions"] == ["approve", "ignore"] for item in listed)

    approved = analyzed_client.post(f"{prefix}/findings/{finding_id}/approve", headers=ACTOR, json={"note": "ok"})
    assert approved.status_code == 200
    body = approved.json()
    assert body["finding"]["status"] == "approved"
    assert body["finding"]["allowed_actions"] == ["reopen"]
    (event,) = body["audit"]
    assert (event["action"], event["from_status"], event["to_status"]) == ("approve", "open", "approved")
    assert (event["actor"], event["note"]) == ("alice@example.com", "ok")

    again = analyzed_client.post(f"{prefix}/findings/{finding_id}/approve", headers=ACTOR)
    assert again.status_code == 409 and again.headers["content-type"] == PROBLEM
    reopened = analyzed_client.post(f"{prefix}/findings/{finding_id}/reopen", headers=ACTOR)
    assert reopened.json()["finding"]["status"] == "open" and len(reopened.json()["audit"]) == 2
    assert len(_ids(analyzed_client, prefix, status="approved")) == 0


def test_action_errors(analyzed_client: TestClient, settings: Settings) -> None:
    prefix = settings.api_v1_prefix
    finding_id = _ids(analyzed_client, prefix)[0]
    url = f"{prefix}/findings/{finding_id}"
    assert analyzed_client.post(f"{url}/approve").status_code == 422  # no actor
    assert analyzed_client.post(f"{url}/approve", headers={"X-Actor": "bad\nname"}).status_code == 422
    assert analyzed_client.post(f"{url}/delete", headers=ACTOR).status_code == 422  # unknown action
    assert analyzed_client.post(f"{url}/approve", headers=ACTOR, json={"note": "x" * 2001}).status_code == 422
    assert analyzed_client.post(f"{url}/approve", headers=ACTOR, json={"extra": 1}).status_code == 422
    assert analyzed_client.post(f"{prefix}/findings/99999/approve", headers=ACTOR).status_code == 404
    assert analyzed_client.get(f"{prefix}/findings/99999").status_code == 404
    assert analyzed_client.get(f"{prefix}/findings/0").status_code == 422
    assert analyzed_client.get(url).json()["audit"] == []  # nothing was recorded


def test_summary(analyzed_client: TestClient, settings: Settings) -> None:
    prefix = settings.api_v1_prefix
    finding_id = _ids(analyzed_client, prefix)[0]
    analyzed_client.post(f"{prefix}/findings/{finding_id}/approve", headers=ACTOR)
    body = analyzed_client.get(f"{prefix}/summary").json()
    assert body["findings_by_status"] == {"open": 12, "approved": 1, "ignored": 0}
    (usd,) = body["currencies"]
    assert usd["currency"] == "USD" and float(usd["total_spend"]) > 0
    assert float(usd["potential_monthly_savings"]) >= float(usd["approved_monthly_savings"]) > 0
    assert set(usd["breakdowns"]) == {"rule", "provider", "region"}
    assert {row["key"] for row in usd["breakdowns"]["provider"]} == {"aws", "azure"}


def test_summary_on_empty_database(client: TestClient, settings: Settings) -> None:
    body = client.get(f"{settings.api_v1_prefix}/summary").json()
    assert body == {"findings_by_status": {"open": 0, "approved": 0, "ignored": 0}, "currencies": []}
