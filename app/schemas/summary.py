"""Summary response."""

from datetime import datetime
from decimal import Decimal

from app.core.enums import FindingStatus
from app.schemas.base import ReadModel


class BreakdownRead(ReadModel):
    """Savings of one rule, provider or region."""

    key: str | None
    findings: int
    monthly_savings: Decimal


class CurrencySummaryRead(ReadModel):
    """KPIs of one currency."""

    currency: str
    total_spend: Decimal
    period_start: datetime | None
    period_end: datetime | None
    potential_monthly_savings: Decimal
    approved_monthly_savings: Decimal
    breakdowns: dict[str, list[BreakdownRead]]


class SummaryRead(ReadModel):
    """Dashboard summary."""

    findings_by_status: dict[FindingStatus, int]
    currencies: list[CurrencySummaryRead]
