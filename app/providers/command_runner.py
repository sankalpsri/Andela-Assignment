"""Runs remediation commands as child processes (ADR 0004): no shell, a timeout, truncated output."""

import shutil
import subprocess  # nosec B404 - argv lists only (no shell); programs are allow-listed by ExecutionService
from collections.abc import Callable, Sequence

import structlog

from app.core.errors import RemediationError
from app.core.execution.models import CommandResult

logger = structlog.stdlib.get_logger(__name__)

type Which = Callable[[str], str | None]


class SubprocessRunner:
    """`CommandRunner` over `subprocess.run`. The output is returned to the caller and never logged."""

    def __init__(self, timeout_s: float, output_max_chars: int, which: Which = shutil.which) -> None:
        self._timeout_s = timeout_s
        self._output_max_chars = output_max_chars
        self._which = which

    def run(self, argv: Sequence[str]) -> CommandResult:
        """Run `argv` (its program is looked up on PATH) and return the exit code and output tail.

        Raises:
            RemediationError: if the program is not installed, cannot start, or exceeds the timeout.
        """
        program = self._which(argv[0])
        if program is None:
            raise RemediationError(f"the '{argv[0]}' CLI is not installed on the API host")
        try:
            completed = subprocess.run(  # noqa: S603  # nosec B603 - argv list, no shell, allow-listed program
                [program, *argv[1:]], capture_output=True, text=True, timeout=self._timeout_s, check=False
            )
        except subprocess.TimeoutExpired as exc:  # translate: the step failed
            raise RemediationError(f"'{argv[0]}' did not finish within {self._timeout_s:g} s") from exc
        except OSError as exc:  # translate: the program could not start
            raise RemediationError(f"'{argv[0]}' could not start: {exc.strerror}") from exc
        logger.debug("command_finished", program=argv[0], exit_code=completed.returncode)
        output = f"{completed.stdout}{completed.stderr}"
        return CommandResult(completed.returncode, output[-self._output_max_chars :])
