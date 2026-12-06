"""Dev tooling: elapsed-time report and the sample generator CLI."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import elapsed
import pytest

import generate_samples

START = datetime(2026, 12, 5, 18, 54, 15, tzinfo=UTC)


@pytest.mark.parametrize(
    ("delta", "expected"),
    [
        (timedelta(0), "0h 00m"),
        (timedelta(minutes=59, seconds=59), "0h 59m"),
        (timedelta(hours=3, minutes=7), "3h 07m"),
        (timedelta(minutes=-5), "0h 00m"),
    ],
)
def test_format_elapsed(delta: timedelta, expected: str) -> None:
    assert elapsed.format_elapsed(START, START + delta) == expected


def test_main_reads_the_timer_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    timer = tmp_path / ".timer_start"
    timer.write_text("2026-12-05T18:54:15.843Z\n", encoding="utf-8")
    elapsed.main(timer)
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "start_utc=2026-12-05T18:54:15.843000+00:00"
    assert lines[-1].startswith("elapsed=")


def test_report_lines() -> None:
    report = elapsed.report(START, START + timedelta(hours=1, minutes=2))
    assert [line.split("=", 1)[0] for line in report] == ["start_utc", "now_utc", "now_local", "elapsed"]
    assert report[-1] == "elapsed=1h 02m"


def test_generator_cli_writes_the_same_files_as_committed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert generate_samples.main(["--output", str(tmp_path)]) == 0
    committed = Path(__file__).resolve().parents[2] / "sample_data"
    for name in ["aws_billing.csv", "azure_billing.json", "metrics.csv", "expected_findings.json"]:
        assert (tmp_path / name).read_bytes() == (committed / name).read_bytes(), name
    output = capsys.readouterr().out
    assert "Planted findings (13)" in output
    assert "Decoys / noise that must NOT be flagged (15)" in output


def _scan(files: list[Path], monkeypatch: pytest.MonkeyPatch) -> int:
    import io

    import scan_secrets

    monkeypatch.setattr("sys.stdin", io.StringIO("\0".join(str(path) for path in files)))
    return scan_secrets.main()


def test_secret_scan_flags_a_new_secret(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    leaked = tmp_path / "leak.py"
    fake_key = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYzq3x7Lp9Qa"  # pragma: allowlist secret  # fake, for the scanner
    leaked.write_text(f'aws_secret_access_key = "{fake_key}"\n', encoding="utf-8")
    assert _scan([leaked], monkeypatch) != 0


def test_secret_scan_passes_clean_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clean = tmp_path / "clean.py"
    clean.write_text('GREETING = "hello"\n', encoding="utf-8")
    assert _scan([clean], monkeypatch) == 0


def test_secrets_baseline_holds_only_reviewed_false_positives() -> None:
    import json

    baseline = json.loads((Path(__file__).resolve().parents[2] / ".secrets.baseline").read_text(encoding="utf-8"))
    flagged = [entry for entries in baseline["results"].values() for entry in entries]
    assert all(entry.get("is_secret") is False for entry in flagged)


def test_secret_scan_reruns_once_after_a_baseline_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    import io

    import scan_secrets

    results = iter([scan_secrets.BASELINE_UPDATED, 0])
    calls: list[list[str]] = []

    def fake_scan(files: list[str]) -> int:
        calls.append(files)
        return next(results)

    monkeypatch.setattr(scan_secrets, "_scan", fake_scan)
    monkeypatch.setattr("sys.stdin", io.StringIO("a.py\0b.py\0"))
    assert scan_secrets.main() == 0
    assert calls == [["a.py", "b.py"], ["a.py", "b.py"]]
