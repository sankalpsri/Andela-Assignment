"""Execute the generated remediation commands of approved findings (ADR 0004).

Safety: only approved findings run, only allow-listed programs, never through a shell, a finding that
already executed is skipped, a live run needs the configured confirmation phrase, and every live run is
written to the finding's audit trail.
"""

import shlex
from collections.abc import Sequence

import structlog

from app.core.enums import ExecutionOutcome, FindingStatus
from app.core.errors import RemediationError, ValidationError
from app.core.execution.models import ExecutionOptions, ExecutionReport, ExecutionRequest, FindingRun, StepRun
from app.core.findings.models import FindingDetail, NewAuditEvent
from app.core.interfaces import Clock, CommandRunner, UnitOfWork, WorkflowRepositories
from app.core.remediation.models import RemediationPlan
from app.core.remediation.registry import GeneratorRegistry

logger = structlog.stdlib.get_logger(__name__)
EXECUTABLE_STATUS = FindingStatus.APPROVED  # security invariant (AGENTS §9): only approved findings run
EXECUTED_ACTION = "execute"  # audit action of a successful run; a finding with one is never run again
FAILED_ACTION = "execute_failed"  # audit action of a failed run (it may be retried)
AUDIT_ACTIONS = {True: EXECUTED_ACTION, False: FAILED_ACTION}  # keyed by "all commands succeeded"

type Command = tuple[str, list[str]]  # step title, argv


class ExecutionService:
    """Runs approved findings' commands one finding at a time; one failure never stops the others."""

    def __init__(
        self,
        unit_of_work: UnitOfWork[WorkflowRepositories],
        generators: GeneratorRegistry,
        runner: CommandRunner,
        options: ExecutionOptions,
        clock: Clock,
    ) -> None:
        self._uow = unit_of_work
        self._generators = generators
        self._runner = runner
        self._options = options
        self._clock = clock

    def execute(self, request: ExecutionRequest) -> ExecutionReport:
        """Run (or, in a dry run, list) the commands of each requested finding.

        Raises:
            ValidationError: if execution is disabled, or a live run lacks the confirmation phrase.
            PersistenceError: if reading findings or writing the audit trail fails.
        """
        self._check(request)
        finding_ids = list(dict.fromkeys(request.finding_ids))  # each finding once, request order kept
        logger.info("execution_started", findings=len(finding_ids), dry_run=request.is_dry_run)
        runs = tuple(self._one(finding_id, request) for finding_id in finding_ids)
        outcomes = [run.outcome.value for run in runs]
        logger.info("execution_finished", **{outcome: outcomes.count(outcome) for outcome in set(outcomes)})
        return ExecutionReport(request.is_dry_run, runs)

    def _check(self, request: ExecutionRequest) -> None:
        if not self._options.is_enabled:
            raise ValidationError("command execution is disabled (EXECUTION__ENABLED=false)")
        if not request.is_dry_run and request.confirm != self._options.confirm_phrase:
            raise ValidationError(f"type {self._options.confirm_phrase} to confirm a live run")

    def _one(self, finding_id: int, request: ExecutionRequest) -> FindingRun:
        with self._uow() as repositories:
            detail = repositories.findings.get(finding_id)
        reason = _skip_reason(detail)
        if detail is None or reason:
            return FindingRun(finding_id, ExecutionOutcome.SKIPPED, reason, ())
        try:
            commands = self._commands(self._generators.for_finding(detail.finding).generate(detail.finding))
        except RemediationError as exc:  # per-item recovery: reported, the other findings continue
            return FindingRun(finding_id, ExecutionOutcome.FAILED, str(exc), ())
        if request.is_dry_run:
            steps = tuple(StepRun(title, shlex.join(argv), None, "") for title, argv in commands)
            return FindingRun(finding_id, ExecutionOutcome.DRY_RUN, f"{len(steps)} command(s) would run", steps)
        return self._run(finding_id, commands, request.actor)

    def _commands(self, plan: RemediationPlan) -> list[Command]:
        """Argv per runnable step; commented-out steps are for a human and never run.

        Raises:
            RemediationError: if a step would run a program that is not allow-listed.
        """
        commands = [(step.title, shlex.split(step.cli)) for step in plan.steps if not step.is_commented]
        refused = sorted({argv[0] for _, argv in commands if argv[0] not in self._options.allowed_programs})
        if refused:
            raise RemediationError(f"program(s) not allowed by execution.allowed_programs: {', '.join(refused)}")
        return commands

    def _run(self, finding_id: int, commands: Sequence[Command], actor: str) -> FindingRun:
        steps: list[StepRun] = []
        for title, argv in commands:
            step = self._step(title, argv)
            steps.append(step)
            if step.exit_code != 0:
                break  # later steps depend on earlier ones (e.g. delete after backup)
        is_success = len(steps) == len(commands) and all(step.exit_code == 0 for step in steps)
        message = _summary(steps, len(commands), is_success)
        self._audit(finding_id, AUDIT_ACTIONS[is_success], actor, message)
        outcome = ExecutionOutcome.SUCCEEDED if is_success else ExecutionOutcome.FAILED
        logger.info("finding_executed", finding_id=finding_id, outcome=outcome.value, commands=len(steps))
        return FindingRun(finding_id, outcome, message, tuple(steps))

    def _step(self, title: str, argv: list[str]) -> StepRun:
        command = shlex.join(argv)
        try:
            result = self._runner.run(argv)
        except RemediationError as exc:  # recover: the step is reported as failed, the run stops here
            logger.warning("command_failed_to_start", program=argv[0], error=type(exc).__name__)
            return StepRun(title, command, None, str(exc))
        return StepRun(title, command, result.exit_code, result.output)

    def _audit(self, finding_id: int, action: str, actor: str, note: str) -> None:
        status = EXECUTABLE_STATUS
        event = NewAuditEvent(finding_id, action, status, status, actor, note, self._clock.now())
        with self._uow() as repositories:
            repositories.findings.add_audit_event(event)


def _skip_reason(detail: FindingDetail | None) -> str:
    if detail is None:
        return "finding not found"
    if detail.finding.status != EXECUTABLE_STATUS:
        return f"status is '{detail.finding.status}', only approved findings run"
    executed = [entry.at for entry in detail.audit if entry.action == EXECUTED_ACTION]
    return f"already executed on {executed[-1]:%Y-%m-%d %H:%M} UTC" if executed else ""


def _summary(steps: Sequence[StepRun], total: int, is_success: bool) -> str:
    if is_success:
        return f"all {total} command(s) succeeded"
    last = steps[-1]
    code = "could not start" if last.exit_code is None else f"exit code {last.exit_code}"
    return f"stopped at '{last.title}' ({code}) after {len(steps)} of {total} command(s)"
