"""Shell and Python script renderers: dry-run default, commented steps, safe comments, valid syntax."""

import shutil
import subprocess  # nosec B404 - runs `bash -n` (syntax check only) on generated text in tests
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.core.enums import Confidence, Provider
from app.core.remediation.models import RemediationPlan, RemediationStep, ScriptBundle, SkippedFinding
from app.core.remediation.scripts import PythonScriptRenderer, ShellScriptRenderer
from app.core.remediation.scripts.common import comment

STEPS = (
    RemediationStep("Snapshot", "aws ec2 create-snapshot --volume-id vol-1", "ec2('us-east-1').create_snapshot()",
                    is_destructive=False, is_commented=False),
    RemediationStep("Delete", "aws ec2 delete-volume --volume-id vol-1", "ec2('us-east-1').delete_volume()",
                    is_destructive=True, is_commented=False),
    RemediationStep("Terminate", "aws ec2 terminate-instances --instance-ids i-1",
                    "ec2('us-east-1').terminate_instances()", is_destructive=True, is_commented=True),
)  # fmt: skip
PLAN = RemediationPlan(3, "unattached_disk", Provider.AWS, "disk", "vol-1", Confidence.HIGH, Decimal("12.5"),
                       "USD\nrm -rf /", STEPS)  # fmt: skip


def _bundle(is_dry_run_default: bool = True) -> ScriptBundle:
    skipped = (SkippedFinding(4, "resource ID is not valid\n$(reboot)"),)
    return ScriptBundle(datetime(2026, 12, 6, tzinfo=UTC), is_dry_run_default, (PLAN,), skipped, {"EUR": Decimal(2)})


def _bash_available() -> bool:
    bash = shutil.which("bash")
    return bash is not None and subprocess.run([bash, "-c", "true"], check=False).returncode == 0  # noqa: S603  # nosec B603


def test_comment_drops_control_characters() -> None:
    assert comment("a\nb\r\x1bc") == "# abc"


def test_shell_script() -> None:
    script = ShellScriptRenderer().render(_bundle())
    lines = script.splitlines()
    assert lines[0] == "#!/usr/bin/env bash" and 'DRY_RUN="${DRY_RUN:-1}"' in lines
    assert "run aws ec2 create-snapshot --volume-id vol-1" in lines
    assert "# [DESTRUCTIVE] Delete" in lines and "run aws ec2 delete-volume --volume-id vol-1" in lines
    assert "# run aws ec2 terminate-instances --instance-ids i-1" in lines  # commented step stays commented
    assert "Estimated monthly savings: 2.00 EUR" in script and "#4: resource ID is not valid$(reboot)" in script
    assert all(line.startswith("#") for line in lines if "rm -rf" in line or "reboot" in line)
    assert 'DRY_RUN="${DRY_RUN:-0}"' in ShellScriptRenderer().render(_bundle(is_dry_run_default=False))


@pytest.mark.skipif(not _bash_available(), reason="bash not available")
def test_shell_script_syntax_and_dry_run_output() -> None:
    bash = shutil.which("bash") or "bash"
    # Bytes, not text: text mode on Windows turns LF into CRLF on stdin, which WSL bash rejects.
    script = ShellScriptRenderer().render(_bundle()).encode("utf-8")
    assert subprocess.run([bash, "-n"], input=script, check=False).returncode == 0  # noqa: S603  # nosec B603
    # Executing in dry-run only prints (no aws CLI needed): proves nothing is run by default.
    result = subprocess.run([bash, "-s"], input=script, capture_output=True, check=False)  # noqa: S603  # nosec B603
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    assert result.stdout.decode("utf-8").splitlines() == [
        "[dry-run] aws ec2 create-snapshot --volume-id vol-1",
        "[dry-run] aws ec2 delete-volume --volume-id vol-1",
    ]


def test_python_script(capsys: pytest.CaptureFixture[str]) -> None:
    script = PythonScriptRenderer().render(_bundle())
    lines = script.splitlines()
    assert lines[0] == "#!/usr/bin/env python3" and 'DRY_RUN = os.environ.get("DRY_RUN", "1") != "0"' in lines
    assert (
        "run('Snapshot', \"ec2('us-east-1').create_snapshot()\", lambda: ec2('us-east-1').create_snapshot())" in lines
    )
    assert any(line.startswith("# run('Terminate'") for line in lines)
    code = compile(script, "remediation.py", "exec")
    exec(code, {"__name__": "generated"})  # noqa: S102  # nosec B102 - dry-run: prints only, SDK clients are never created
    assert capsys.readouterr().out.splitlines() == [
        "[dry-run] Snapshot: ec2('us-east-1').create_snapshot()",
        "[dry-run] Delete: ec2('us-east-1').delete_volume()",
    ]


def test_renderer_metadata() -> None:
    assert (ShellScriptRenderer().format, ShellScriptRenderer().media_type) == ("sh", "text/x-shellscript")
    assert (PythonScriptRenderer().format, PythonScriptRenderer().media_type) == ("py", "text/x-python")
