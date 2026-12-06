"""ExecutionService with a fake command runner, and SubprocessRunner (no real cloud call is ever made)."""

import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.bootstrap import build_generators
from app.config.settings import Settings
from app.core.enums import Confidence, ExecutionOutcome, FindingStatus, Provider
from app.core.errors import RemediationError, ValidationError
from app.core.execution.models import CommandResult, ExecutionOptions, ExecutionRequest
from app.core.execution.service import EXECUTED_ACTION, FAILED_ACTION, ExecutionService
from app.core.findings.models import AuditEntry, FindingDetail, FindingView, NewAuditEvent
from app.providers.command_runner import SubprocessRunner
from tests.factories import FixedClock

NOW = datetime(2026, 12, 6, 9, tzinfo=UTC)
OPTIONS = ExecutionOptions(is_enabled=True, confirm_phrase="EXECUTE", allowed_programs=frozenset({"aws", "az"}))


def _finding(
    finding_id: int, status: FindingStatus = FindingStatus.APPROVED, resource_type: str = "disk"
) -> FindingView:
    resource = {"disk": "vol-0123456789abcdef0", "vm": "i-0123456789abcdef0"}[resource_type]
    return FindingView(
        finding_id, "unattached_disk", Provider.AWS, resource, resource_type, "us-east-1", "USD", Decimal("5"),
        Confidence.HIGH, (), status, NOW, NOW,
    )  # fmt: skip


@dataclass
class FakeStore:
    details: dict[int, FindingDetail]
    events: list[NewAuditEvent] = field(default_factory=list)

    def get(self, finding_id: int) -> FindingDetail | None:
        return self.details.get(finding_id)

    def add_audit_event(self, event: NewAuditEvent) -> None:
        self.events.append(event)


@dataclass
class FakeRepositories:
    findings: FakeStore


class FakeUnitOfWork:
    def __init__(self, store: FakeStore) -> None:
        self.store = store

    @contextmanager
    def __call__(self) -> Iterator[FakeRepositories]:
        yield FakeRepositories(self.store)


@dataclass
class FakeRunner:
    exit_codes: list[int] = field(default_factory=list)
    calls: list[list[str]] = field(default_factory=list)
    error: RemediationError | None = None

    def run(self, argv: Sequence[str]) -> CommandResult:
        self.calls.append(list(argv))
        if self.error:
            raise self.error
        code = self.exit_codes.pop(0) if self.exit_codes else 0
        return CommandResult(code, f"ran {argv[2]}")


def _service(
    settings: Settings, store: FakeStore, runner: FakeRunner, options: ExecutionOptions = OPTIONS
) -> ExecutionService:
    return ExecutionService(FakeUnitOfWork(store), build_generators(settings), runner, options, FixedClock(NOW))  # type: ignore[arg-type]


def _store(*findings: FindingView, audit: tuple[AuditEntry, ...] = ()) -> FakeStore:
    return FakeStore({finding.id: FindingDetail(finding, audit) for finding in findings})


def _live(*ids: int) -> ExecutionRequest:
    return ExecutionRequest(ids, "ann", is_dry_run=False, confirm="EXECUTE")


def test_live_run_executes_each_step_in_order_and_audits(settings: Settings) -> None:
    store, runner = _store(_finding(1)), FakeRunner()
    report = _service(settings, store, runner).execute(_live(1))
    (run,) = report.runs
    assert run.outcome is ExecutionOutcome.SUCCEEDED
    assert [call[:3] for call in runner.calls] == [["aws", "ec2", "create-snapshot"], ["aws", "ec2", "delete-volume"]]
    assert [step.exit_code for step in run.steps] == [0, 0]
    assert run.steps[1].command == "aws ec2 delete-volume --region us-east-1 --volume-id vol-0123456789abcdef0"
    (event,) = store.events
    assert (event.action, event.actor, event.from_status, event.to_status) == (
        EXECUTED_ACTION, "ann", FindingStatus.APPROVED, FindingStatus.APPROVED
    )  # fmt: skip
    assert event.note == "all 2 command(s) succeeded"


def test_a_failing_step_stops_that_finding_but_not_the_others(settings: Settings) -> None:
    store, runner = _store(_finding(1), _finding(2)), FakeRunner(exit_codes=[0, 255, 0, 0])
    report = _service(settings, store, runner).execute(_live(1, 2))
    assert [run.outcome for run in report.runs] == [ExecutionOutcome.FAILED, ExecutionOutcome.SUCCEEDED]
    assert report.runs[0].message == "stopped at 'Delete the volume' (exit code 255) after 2 of 2 command(s)"
    assert [event.action for event in store.events] == [FAILED_ACTION, EXECUTED_ACTION]


def test_a_command_that_cannot_start_is_reported(settings: Settings) -> None:
    runner = FakeRunner(error=RemediationError("the 'aws' CLI is not installed on the API host"))
    (run,) = _service(settings, _store(_finding(1)), runner).execute(_live(1)).runs
    assert run.outcome is ExecutionOutcome.FAILED
    assert run.steps[0].exit_code is None
    assert "not installed" in run.steps[0].output
    assert "could not start" in run.message


def test_dry_run_lists_commands_without_running_or_auditing(settings: Settings) -> None:
    store, runner = _store(_finding(1, resource_type="vm")), FakeRunner()
    request = ExecutionRequest([1], "ann", is_dry_run=True, confirm=None)
    (run,) = _service(settings, store, runner).execute(request).runs
    assert run.outcome is ExecutionOutcome.DRY_RUN
    assert [step.title for step in run.steps] == [
        "Stop the instance (reversible)",
        "Create an AMI backup of the instance",
    ]
    assert runner.calls == [] and store.events == []  # the commented-out terminate step is never included


def test_only_approved_findings_run_once(settings: Settings) -> None:
    executed = AuditEntry(9, 3, EXECUTED_ACTION, FindingStatus.APPROVED, FindingStatus.APPROVED, "ann", None, NOW)
    store = _store(_finding(1, FindingStatus.OPEN), _finding(3), audit=(executed,))
    runner = FakeRunner()
    runs = _service(settings, store, runner).execute(_live(1, 3, 4, 3)).runs
    assert [(run.finding_id, run.outcome) for run in runs] == [
        (1, ExecutionOutcome.SKIPPED), (3, ExecutionOutcome.SKIPPED), (4, ExecutionOutcome.SKIPPED)
    ]  # fmt: skip
    assert [run.message for run in runs] == [
        "status is 'open', only approved findings run", "already executed on 2026-12-06 09:00 UTC", "finding not found"
    ]  # fmt: skip
    assert runner.calls == []


def test_ungeneratable_findings_fail_without_running(settings: Settings) -> None:
    finding = _finding(1)
    broken = FindingView(
        1, finding.rule_id, finding.provider, "vol-; rm -rf /", "disk", "us-east-1", "USD", Decimal(1),
        Confidence.HIGH, (), FindingStatus.APPROVED, NOW, NOW,
    )  # fmt: skip
    runner = FakeRunner()
    (run,) = _service(settings, _store(broken), runner).execute(_live(1)).runs
    assert run.outcome is ExecutionOutcome.FAILED
    assert runner.calls == []


def test_programs_outside_the_allow_list_never_run(settings: Settings) -> None:
    options = ExecutionOptions(True, "EXECUTE", frozenset({"az"}))
    runner = FakeRunner()
    (run,) = _service(settings, _store(_finding(1)), runner, options).execute(_live(1)).runs
    assert (run.outcome, run.message) == (
        ExecutionOutcome.FAILED,
        "program(s) not allowed by execution.allowed_programs: aws",
    )
    assert runner.calls == []


@pytest.mark.parametrize(
    ("options", "request_", "message"),
    [
        (ExecutionOptions(False, "EXECUTE", frozenset({"aws"})), ExecutionRequest([1], "ann", True, None), "disabled"),
        (OPTIONS, ExecutionRequest([1], "ann", False, None), "type EXECUTE"),
        (OPTIONS, ExecutionRequest([1], "ann", False, "execute"), "type EXECUTE"),
    ],
)
def test_live_runs_need_confirmation_and_enabled_execution(
    settings: Settings, options: ExecutionOptions, request_: ExecutionRequest, message: str
) -> None:
    runner = FakeRunner()
    with pytest.raises(ValidationError, match=message):
        _service(settings, _store(_finding(1)), runner, options).execute(request_)
    assert runner.calls == []


def test_subprocess_runner_returns_exit_code_and_output_tail() -> None:
    runner = SubprocessRunner(timeout_s=30, output_max_chars=6, which=lambda name: sys.executable)
    result = runner.run(["python", "-c", "import sys; print('hello world'); sys.exit(3)"])
    assert (result.exit_code, result.output.strip()) == (3, "world")


def test_subprocess_runner_reports_a_missing_program() -> None:
    with pytest.raises(RemediationError, match="not installed"):
        SubprocessRunner(30, 100, which=lambda name: None).run(["aws", "sts", "get-caller-identity"])


def test_subprocess_runner_times_out() -> None:
    runner = SubprocessRunner(timeout_s=0.5, output_max_chars=100, which=lambda name: sys.executable)
    with pytest.raises(RemediationError, match=r"did not finish within 0\.5 s"):
        runner.run(["python", "-c", "import time; time.sleep(5)"])


def test_subprocess_runner_reports_a_program_that_cannot_start() -> None:
    runner = SubprocessRunner(30, 100, which=lambda name: "Z:/definitely/missing/program.exe")
    with pytest.raises(RemediationError, match="could not start"):
        runner.run(["aws"])
