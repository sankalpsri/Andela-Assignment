"""Print elapsed time since the user's first message (timestamp stored in .timer_start).

Usage: python scripts/elapsed.py
"""

from datetime import UTC, datetime
from pathlib import Path

TIMER_FILE = Path(__file__).resolve().parent.parent / ".timer_start"
SECONDS_PER_MINUTE = 60  # time arithmetic invariant
MINUTES_PER_HOUR = 60  # time arithmetic invariant


def format_elapsed(start: datetime, now: datetime) -> str:
    """Whole hours and minutes between two aware datetimes, e.g. `3h 07m` (never negative)."""
    minutes = max(0, int((now - start).total_seconds() // SECONDS_PER_MINUTE))
    return f"{minutes // MINUTES_PER_HOUR}h {minutes % MINUTES_PER_HOUR:02d}m"


def report(start: datetime, now: datetime) -> list[str]:
    """The lines printed by `main`: start, now (UTC and local) and the elapsed time."""
    return [
        f"start_utc={start.isoformat()}",
        f"now_utc={now.isoformat(timespec='seconds')}",
        f"now_local={now.astimezone().isoformat(timespec='seconds')}",
        f"elapsed={format_elapsed(start, now)}",
    ]


def main(timer_file: Path = TIMER_FILE) -> None:
    """Read the start timestamp and print the report.

    Raises:
        OSError: if the timer file cannot be read.
        ValueError: if it does not hold an ISO-8601 timestamp.
    """
    start = datetime.fromisoformat(timer_file.read_text(encoding="utf-8").strip())
    print("\n".join(report(start, datetime.now(UTC))))


if __name__ == "__main__":
    main()
