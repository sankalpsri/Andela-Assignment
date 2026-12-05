"""Python script renderer: SDK calls wrapped in `run()`, printed in dry-run and called with DRY_RUN=0."""

from app.core.enums import ScriptFormat
from app.core.remediation.models import RemediationPlan, ScriptBundle
from app.core.remediation.scripts.common import dry_run_flag, emit, header, plan_heading

_DEFAULT_MARKER = "@DRY_RUN_DEFAULT@"
# SDK clients are imported lazily, so a dry-run needs neither boto3 nor the Azure SDK installed.
_PROLOGUE = """import os

DRY_RUN = os.environ.get("DRY_RUN", "@DRY_RUN_DEFAULT@") != "0"


def ec2(region):
    import boto3

    return boto3.client("ec2", region_name=region)


def compute(subscription):
    from azure.identity import DefaultAzureCredential
    from azure.mgmt.compute import ComputeManagementClient

    return ComputeManagementClient(DefaultAzureCredential(), subscription)


def network(subscription):
    from azure.identity import DefaultAzureCredential
    from azure.mgmt.network import NetworkManagementClient

    return NetworkManagementClient(DefaultAzureCredential(), subscription)


def run(title, code, action):
    print(("[dry-run] " if DRY_RUN else "") + title + ": " + code)
    if not DRY_RUN:
        action()"""


class PythonScriptRenderer:
    """`ScriptRenderer` for `.py`."""

    @property
    def format(self) -> ScriptFormat:
        """Python script."""
        return ScriptFormat.PY

    @property
    def media_type(self) -> str:
        """Media type of a Python script."""
        return "text/x-python"

    def render(self, bundle: ScriptBundle) -> str:
        """The Python script. SDK values are already Python literals."""
        lines = ["#!/usr/bin/env python3", *header(bundle, "Python script"), ""]
        lines.append(_PROLOGUE.replace(_DEFAULT_MARKER, dry_run_flag(bundle)))
        for plan in bundle.plans:
            lines.extend(_plan_lines(plan))
        return "\n".join(lines) + "\n"


def _plan_lines(plan: RemediationPlan) -> list[str]:
    lines = ["", "", plan_heading(plan)]
    for step in plan.steps:
        lines.extend(emit(f"run({step.title!r}, {step.sdk!r}, lambda: {step.sdk})", step))
    return lines
