"""HTTP contract of /api/v1/rules and /api/v1/remediation/execute (a fake runner: nothing real is run)."""

from collections.abc import Sequence

from fastapi.testclient import TestClient

from app.api.routes.remediation import get_execution_service
from app.bootstrap import build_generators
from app.config.settings import Settings
from app.core.execution.models import CommandResult, ExecutionOptions
from app.core.execution.service import ExecutionService
from app.core.time import SystemClock
from app.db.finding_repositories import SqlWorkflowRepositories
from app.db.unit_of_work import SqlUnitOfWork

ACTOR = {"X-Actor": "alice"}


class RecordingRunner:
    """Answers every command with exit code 0 and records it."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def run(self, argv: Sequence[str]) -> CommandResult:
        self.calls.append(list(argv))
        return CommandResult(0, "ok")


def test_rules_list_save_and_reset(client: TestClient, settings: Settings) -> None:
    prefix = f"{settings.api_v1_prefix}/rules"
    items = client.get(prefix).json()["items"]
    assert [item["rule_id"] for item in items] == ["unattached_disk", "idle_public_ip", "idle_vm", "old_snapshot"]
    assert items[3]["params"][0] == {
        "name": "max_age_days", "value": 90.0, "default": 90.0, "is_integer": True, "minimum": 0.0,
        "is_minimum_exclusive": True, "maximum": None,
    }  # fmt: skip

    saved = client.put(
        f"{prefix}/old_snapshot", headers=ACTOR, json={"is_enabled": False, "params": {"max_age_days": 30}}
    )
    assert saved.status_code == 200
    body = saved.json()
    assert (body["is_enabled"], body["params"][0]["value"], body["updated_by"]) == (False, 30.0, "alice")
    assert client.get(prefix).json()["items"][3]["is_enabled"] is False  # saved

    reset = client.delete(f"{prefix}/old_snapshot").json()
    assert (reset["is_enabled"], reset["params"][0]["value"], reset["updated_by"]) == (True, 90.0, None)


def test_rule_updates_are_validated(client: TestClient, settings: Settings) -> None:
    prefix = f"{settings.api_v1_prefix}/rules"
    assert client.put(f"{prefix}/old_snapshot", json={"is_enabled": True}).status_code == 422  # no actor
    bad_value = client.put(
        f"{prefix}/old_snapshot", headers=ACTOR, json={"is_enabled": True, "params": {"max_age_days": 0}}
    )
    assert bad_value.status_code == 422 and "greater than 0" in bad_value.json()["detail"]
    unknown = client.put(f"{prefix}/old_snapshot", headers=ACTOR, json={"is_enabled": True, "params": {"x": 1}})
    assert unknown.status_code == 422
    extra = client.put(f"{prefix}/old_snapshot", headers=ACTOR, json={"is_enabled": True, "other": 1})
    assert extra.status_code == 422
    assert client.put(f"{prefix}/nope", headers=ACTOR, json={"is_enabled": True}).status_code == 404
    assert client.delete(f"{prefix}/nope").status_code == 404


def _approved_disk(client: TestClient, prefix: str) -> int:
    items = client.get(f"{prefix}/findings", params={"rule_id": "unattached_disk"}).json()["items"]
    finding_id = next(item["id"] for item in items if item["resource_id"].startswith("vol-"))
    client.post(f"{prefix}/findings/{finding_id}/approve", headers=ACTOR)
    return int(finding_id)


def test_execute_dry_run_lists_the_commands(analyzed_client: TestClient, settings: Settings) -> None:
    prefix = settings.api_v1_prefix
    finding_id = _approved_disk(analyzed_client, prefix)
    response = analyzed_client.post(
        f"{prefix}/remediation/execute", headers=ACTOR, json={"finding_ids": [finding_id], "dry_run": True}
    )
    assert response.status_code == 200
    (run,) = response.json()["runs"]
    assert (run["outcome"], len(run["steps"]), run["steps"][0]["exit_code"]) == ("dry_run", 2, None)
    assert run["steps"][1]["command"].startswith("aws ec2 delete-volume")


def test_execute_live_runs_audits_and_never_repeats(analyzed_client: TestClient, settings: Settings) -> None:
    prefix = settings.api_v1_prefix
    finding_id = _approved_disk(analyzed_client, prefix)
    container = analyzed_client.app.state.container  # type: ignore[attr-defined]
    runner = RecordingRunner()
    service = ExecutionService(
        SqlUnitOfWork(container.database, SqlWorkflowRepositories), build_generators(settings), runner,
        ExecutionOptions(True, "EXECUTE", frozenset({"aws", "az"})), SystemClock(),
    )  # fmt: skip
    analyzed_client.app.dependency_overrides[get_execution_service] = lambda: service  # type: ignore[attr-defined]
    body = {"finding_ids": [finding_id], "dry_run": False, "confirm": "EXECUTE"}
    first = analyzed_client.post(f"{prefix}/remediation/execute", headers=ACTOR, json=body).json()
    assert first["runs"][0]["outcome"] == "succeeded" and len(runner.calls) == 2
    audit = analyzed_client.get(f"{prefix}/findings/{finding_id}").json()["audit"]
    assert [(event["action"], event["actor"]) for event in audit][-1] == ("execute", "alice")
    second = analyzed_client.post(f"{prefix}/remediation/execute", headers=ACTOR, json=body).json()
    assert second["runs"][0]["outcome"] == "skipped" and len(runner.calls) == 2


def test_execute_is_validated(analyzed_client: TestClient, settings: Settings) -> None:
    url = f"{settings.api_v1_prefix}/remediation/execute"
    live = analyzed_client.post(url, headers=ACTOR, json={"finding_ids": [1], "dry_run": False})
    assert live.status_code == 422 and "EXECUTE" in live.json()["detail"]  # refused before anything runs
    assert analyzed_client.post(url, json={"finding_ids": [1], "dry_run": True}).status_code == 422  # no actor
    assert analyzed_client.post(url, headers=ACTOR, json={"finding_ids": [], "dry_run": True}).status_code == 422
    too_many = list(range(1, settings.execution.max_findings + 2))
    assert analyzed_client.post(url, headers=ACTOR, json={"finding_ids": too_many, "dry_run": True}).status_code == 422
