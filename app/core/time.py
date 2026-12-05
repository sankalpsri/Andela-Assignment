"""Time helpers. All timestamps in the system are timezone-aware UTC."""

from datetime import UTC, datetime


def utc_now() -> datetime:
    """Return the current time as a timezone-aware UTC datetime."""
    return datetime.now(UTC)


class SystemClock:
    """`Clock` implementation backed by the system clock."""

    def now(self) -> datetime:
        """Current UTC time."""
        return utc_now()
