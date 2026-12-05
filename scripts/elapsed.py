"""Print elapsed time since the user's first message (timestamp stored in .timer_start).

Usage: python scripts/elapsed.py
"""

from datetime import UTC, datetime
from pathlib import Path

TIMER_FILE = Path(__file__).resolve().parent.parent / ".timer_start"


def main() -> None:
    """Read the start timestamp and print now (UTC + local) and the elapsed time."""
    start = datetime.fromisoformat(TIMER_FILE.read_text(encoding="utf-8").strip())
    now = datetime.now(UTC)
    minutes = int((now - start).total_seconds() // 60)
    print(f"start_utc={start.isoformat()}")
    print(f"now_utc={now.isoformat(timespec='seconds')}")
    print(f"now_local={now.astimezone().isoformat(timespec='seconds')}")
    print(f"elapsed={minutes // 60}h {minutes % 60:02d}m")


if __name__ == "__main__":
    main()
