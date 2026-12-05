"""Plain data produced by the provider scenario builders."""

import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

COST_QUANTUM = Decimal("0.0000000001")  # 10 decimal places, as in AWS CUR


@dataclass(frozen=True)
class PlantedResource:
    """A resource the generator created, with the scenario role it plays."""

    provider: str
    role: str
    resource_id: str
    region: str


@dataclass(frozen=True)
class MetricRow:
    """One row of the generic metrics file."""

    provider: str
    resource_id: str
    avg_cpu_pct: float
    period_days: int


@dataclass
class ProviderScenario:
    """Everything one provider builder produced."""

    billing_rows: list[dict[str, str]] = field(default_factory=list)
    inventory: Any = None
    metrics: list[MetricRow] = field(default_factory=list)
    planted: list[PlantedResource] = field(default_factory=list)


@dataclass(frozen=True)
class BillingPeriod:
    """Inclusive daily billing window ending on `end_date`."""

    end_date: date
    days: int

    @property
    def start_date(self) -> date:
        """First day of the period."""
        return self.end_date - timedelta(days=self.days - 1)

    def last_days(self, count: int) -> list[date]:
        """The final `count` days of the period, oldest first (capped at the period length)."""
        span = min(count, self.days)
        first = self.end_date - timedelta(days=span - 1)
        return [first + timedelta(days=offset) for offset in range(span)]

    def all_days(self) -> list[date]:
        """Every day of the period, oldest first."""
        return self.last_days(self.days)

    def created_before_start(self, rng: random.Random, days_range: tuple[int, int]) -> datetime:
        """A random creation timestamp `days_range` days before the period starts (UTC)."""
        offset = timedelta(days=rng.randint(*days_range), seconds=rng.randint(0, 86_399))
        return datetime.combine(self.start_date, time(), tzinfo=UTC) - offset


@dataclass(frozen=True)
class Charge:
    """Cost and usage quantity of one billing line."""

    cost: Decimal
    amount: Decimal


def money(value: Decimal) -> str:
    """Format a cost with 10 decimal places."""
    return str(value.quantize(COST_QUANTUM))


def quantity(value: Decimal) -> str:
    """Format a usage quantity with 10 decimal places, trailing zeros removed."""
    text = f"{value.quantize(COST_QUANTUM):f}".rstrip("0").rstrip(".")
    return text or "0"


class IdFactory:
    """Deterministic synthetic identifiers (seeded RNG)."""

    def __init__(self, rng: random.Random) -> None:
        self._rng = rng

    def aws(self, prefix: str) -> str:
        """AWS-style ID, e.g. vol-0123456789abcdef0 (17 hex chars after the dash)."""
        return f"{prefix}-0{self._rng.getrandbits(64):016x}"
