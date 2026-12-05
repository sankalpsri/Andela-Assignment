"""HTTP contract of the remediation endpoints."""

from fastapi.testclient import TestClient

from app.config.settings import Settings

ACTOR = {"X-Actor": "alice"}


def _first_id(client: TestClient, prefix: str, rule_id: str) -> int:
    items = client.get(f"{prefix}/findings", params={"rule_id": rule_id}).json()["items"]
    return int(items[0]["id"])


def test_plan(analyzed_client: TestClient, settings: Settings) -> None:
    prefix = settings.api_v1_prefix
    finding_id = _first_id(analyzed_client, prefix, "unattached_disk")
    body = analyzed_client.get(f"{prefix}/findings/{finding_id}/remediation").json()
    assert body["finding_id"] == finding_id and len(body["steps"]) == 2
    snapshot, delete = body["steps"]
    assert (snapshot["is_destructive"], delete["is_destructive"]) == (False, True)
    assert "snapshot" in snapshot["cli"] and "delete" in delete["cli"]
    assert analyzed_client.get(f"{prefix}/findings/99999/remediation").status_code == 404
    assert analyzed_client.get(f"{prefix}/findings/0/remediation").status_code == 422


def test_script_download(analyzed_client: TestClient, settings: Settings) -> None:
    prefix = settings.api_v1_prefix
    none_yet = analyzed_client.get(f"{prefix}/remediation/script")
    assert none_yet.status_code == 422 and "no approved findings" in none_yet.json()["detail"]

    finding_id = _first_id(analyzed_client, prefix, "idle_vm")
    analyzed_client.post(f"{prefix}/findings/{finding_id}/approve", headers=ACTOR)
    shell = analyzed_client.get(f"{prefix}/remediation/script")
    assert shell.status_code == 200 and shell.headers["content-type"].startswith("text/x-shellscript")
    assert shell.headers["content-disposition"].startswith('attachment; filename="cco-remediation-')
    assert 'DRY_RUN="${DRY_RUN:-1}"' in shell.text and f"Finding #{finding_id}:" in shell.text

    python = analyzed_client.get(f"{prefix}/remediation/script", params={"format": "py"})
    assert python.headers["content-type"].startswith("text/x-python")
    assert python.headers["content-disposition"].endswith('.py"')
    compile(python.text, "download.py", "exec")
    assert analyzed_client.get(f"{prefix}/remediation/script", params={"format": "ps1"}).status_code == 422
