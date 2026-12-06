"""Read models and inputs of the findings workflow and the summary."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.core.enums import Confidence, FindingStatus, Provider


@dataclass(frozen=True, slots=True)
class FindingFilter:
    """Optional filters for listing findings (None = no filter)."""

    provider: Provider | None = None
    rule_id: str | None = None
    status: FindingStatus | None = None
    confidence: Confidence | None = None
    min_savings: Decimal | None = None


@dataclass(frozen=True, slots=True)
class FindingView:
    """A stored finding."""

    id: int
    rule_id: str
    provider: Provider
    resource_id: str
    resource_type: str
    region: str | None
    currency: str | None
    est_monthly_savings: Decimal
    confidence: Confidence
    evidence: tuple[str, ...]
    status: FindingStatus
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One immutable audit-trail entry."""

    id: int
    finding_id: int
    action: str
    from_status: FindingStatus
    to_status: FindingStatus
    actor: str
    note: str | None
    at: datetime


@dataclass(frozen=True, slots=True)
class FindingDetail:
    """A finding with its audit trail (oldest first)."""

    finding: FindingView
    audit: tuple[AuditEntry, ...]


@dataclass(frozen=True, slots=True)
class NewAuditEvent:
    """An audit entry to append."""

    finding_id: int
    action: str  # a review action (`FindingAction`) or an execution outcome (`execute`, `execute_failed`)
    from_status: FindingStatus
    to_status: FindingStatus
    actor: str
    note: str | None
    at: datetime


@dataclass(frozen=True, slots=True)
class SavingsGroup:
    """Findings sharing currency, status, rule, provider and region (from a GROUP BY)."""

    currency: str | None
    status: FindingStatus
    rule_id: str
    provider: Provider
    region: str | None
    findings: int
    monthly_savings: Decimal


@dataclass(frozen=True, slots=True)
class SpendTotal:
    """Billed cost of one currency over the billed period."""

    currency: str
    total: Decimal
    period_start: datetime
    period_end: datetime


@dataclass(frozen=True, slots=True)
class Breakdown:
    """Savings of one value of a dimension (a rule, a provider or a region)."""

    key: str | None
    findings: int
    monthly_savings: Decimal


@dataclass(frozen=True, slots=True)
class CurrencySummary:
    """KPIs of one currency (R10: currencies are never added together)."""

    currency: str
    total_spend: Decimal
    period_start: datetime | None
    period_end: datetime | None
    potential_monthly_savings: Decimal
    approved_monthly_savings: Decimal
    breakdowns: Mapping[str, tuple[Breakdown, ...]]


@dataclass(frozen=True, slots=True)
class SavingsSummary:
    """Dashboard summary."""

    findings_by_status: Mapping[FindingStatus, int]
    currencies: tuple[CurrencySummary, ...]
