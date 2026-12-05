"""Pieces shared by the shell and Python renderers (both use `#` comments)."""

from app.core.remediation.models import RemediationPlan, RemediationStep, ScriptBundle

# Text of the generated scripts' header (wording, not settings).
_DRY_RUN_NOTE = {
    True: "Dry-run is ON by default: commands are only printed. Run with DRY_RUN=0 to execute them.",
    False: "Dry-run is OFF by default: commands are executed. Run with DRY_RUN=1 to only print them.",
}


def comment(text: str) -> str:
    """A single comment line. Non-printable characters (newlines, escapes) are dropped, so data can't break out."""
    return "# " + "".join(character for character in text if character.isprintable())


def dry_run_flag(bundle: ScriptBundle) -> str:
    """Default value of the DRY_RUN switch in the script."""
    return "1" if bundle.is_dry_run_default else "0"


def header(bundle: ScriptBundle, script_type: str) -> list[str]:
    """Comment block: what the script does, how dry-run works, which findings it covers and which were skipped."""
    savings = ", ".join(f"{amount:.2f} {currency}" for currency, amount in sorted(bundle.savings_by_currency.items()))
    lines = [
        f"Cloud Cost Optimizer - remediation {script_type}",
        f"Generated {bundle.generated_at.isoformat()} for {len(bundle.plans)} approved finding(s)",
        f"Estimated monthly savings: {savings or 'unknown'}",
        "WARNING: review every step before running it. Nothing in this file has been run.",
        _DRY_RUN_NOTE[bundle.is_dry_run_default],
        "Steps marked [DESTRUCTIVE] cannot be undone. Commented-out steps must be reviewed and uncommented by hand.",
        "Findings:",
        *(f"  #{plan.finding_id} {_describe(plan)}" for plan in bundle.plans),
        *(["Skipped:"] if bundle.skipped else []),
        *(f"  #{item.finding_id}: {item.reason}" for item in bundle.skipped),
    ]
    return [comment(line) for line in lines]


def plan_heading(plan: RemediationPlan) -> str:
    """Comment line introducing a finding's steps."""
    return comment(f"--- Finding #{plan.finding_id}: {_describe(plan)} ---")


def step_comment(step: RemediationStep) -> str:
    """Comment line describing a step."""
    marker = "[DESTRUCTIVE] " if step.is_destructive else ""
    suffix = " (commented out: review before uncommenting)" if step.is_commented else ""
    return comment(f"{marker}{step.title}{suffix}")


def emit(line: str, step: RemediationStep) -> list[str]:
    """The step's description and its line, commented out when the step requires review."""
    return [step_comment(step), comment(line) if step.is_commented else line]


def _describe(plan: RemediationPlan) -> str:
    savings = f"{plan.est_monthly_savings:.2f} {plan.currency}/month" if plan.currency else "savings unknown"
    kind = f"{plan.provider}/{plan.resource_type}"
    return f"{plan.rule_id} {kind} {plan.resource_id} ({plan.confidence}), {savings}"
