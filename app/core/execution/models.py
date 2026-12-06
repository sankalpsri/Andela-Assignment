"""Execution requests and results."""

from collections.abc import Sequence
from dataclasses import dataclass

from app.core.enums import ExecutionOutcome


@dataclass(frozen=True, slots=True)
class CommandResult:
    """What a command returned."""

    exit_code: int
    output: str


@dataclass(frozen=True, slots=True)
class ExecutionOptions:
    """`execution.*` settings."""

    is_enabled: bool
    confirm_phrase: str
    allowed_programs: frozenset[str]


@dataclass(frozen=True, slots=True)
class ExecutionRequest:
    """Which approved findings to execute, by whom, and whether for real."""

    finding_ids: Sequence[int]
    actor: str
    is_dry_run: bool
    confirm: str | None


@dataclass(frozen=True, slots=True)
class StepRun:
    """One command: its exit code is None when it was not run (dry run, or it could not start)."""

    title: str
    command: str
    exit_code: int | None
    output: str


@dataclass(frozen=True, slots=True)
class FindingRun:
    """Outcome for one finding."""

    finding_id: int
    outcome: ExecutionOutcome
    message: str
    steps: tuple[StepRun, ...]


@dataclass(frozen=True, slots=True)
class ExecutionReport:
    """Outcome for every requested finding, in request order."""

    is_dry_run: bool
    runs: tuple[FindingRun, ...]
