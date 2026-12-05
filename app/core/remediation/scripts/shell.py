"""Bash script renderer: a `run()` wrapper prints commands in dry-run and executes them with DRY_RUN=0."""

from app.core.enums import ScriptFormat
from app.core.remediation.models import RemediationPlan, ScriptBundle
from app.core.remediation.scripts.common import dry_run_flag, emit, header, plan_heading

_DEFAULT_MARKER = "@DRY_RUN_DEFAULT@"
_PROLOGUE = """set -euo pipefail

DRY_RUN="${DRY_RUN:-@DRY_RUN_DEFAULT@}"

run() {
  if [ "$DRY_RUN" = "0" ]; then
    "$@"
  else
    printf '[dry-run]'
    printf ' %q' "$@"
    printf '\\n'
  fi
}"""


class ShellScriptRenderer:
    """`ScriptRenderer` for `.sh`."""

    @property
    def format(self) -> ScriptFormat:
        """Shell script."""
        return ScriptFormat.SH

    @property
    def media_type(self) -> str:
        """Media type of a shell script."""
        return "text/x-shellscript"

    def render(self, bundle: ScriptBundle) -> str:
        """The bash script. CLI values are already shell-quoted by the generator."""
        lines = ["#!/usr/bin/env bash", *header(bundle, "shell script"), ""]
        lines.append(_PROLOGUE.replace(_DEFAULT_MARKER, dry_run_flag(bundle)))
        for plan in bundle.plans:
            lines.extend(_plan_lines(plan))
        return "\n".join(lines) + "\n"


def _plan_lines(plan: RemediationPlan) -> list[str]:
    lines = ["", plan_heading(plan)]
    for step in plan.steps:
        lines.extend(emit(f"run {step.cli}", step))
    return lines
