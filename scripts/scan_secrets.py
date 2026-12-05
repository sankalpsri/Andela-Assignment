"""Scan tracked files for secrets against `.secrets.baseline` (used by check.ps1 and pre-commit).

Usage: git ls-files -z | python scripts/scan_secrets.py
Exit status is non-zero when a new, unreviewed secret is found.
"""

import subprocess  # nosec B404  # runs the detect-secrets hook with a fixed argument list
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ".secrets.baseline"
EXCLUDE = r"(^|/)sample_data/|uv\.lock$"  # generated data and lock hashes are not secrets
BASELINE_UPDATED = 3  # detect-secrets exit code: line numbers in the baseline were refreshed, no new secret


COMMAND = (sys.executable, "-m", "detect_secrets.pre_commit_hook", "--baseline", BASELINE, "--exclude-files", EXCLUDE)


def _scan(files: list[str]) -> int:
    return subprocess.run([*COMMAND, *files], cwd=ROOT, check=False).returncode  # noqa: S603  # nosec B603


def main() -> int:
    """Run `detect-secrets-hook` on the NUL-separated file list read from stdin.

    When the hook only refreshed line numbers in the baseline (exit 3), it runs once more, so the
    result reflects new secrets only.
    """
    files = [name for name in sys.stdin.read().split("\0") if name]
    status = _scan(files)
    return _scan(files) if status == BASELINE_UPDATED else status


if __name__ == "__main__":
    raise SystemExit(main())
