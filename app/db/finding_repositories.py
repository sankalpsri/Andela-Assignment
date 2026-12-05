"""SQLAlchemy implementations of the findings-workflow ports."""

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, func, select, type_coerce, update
from sqlalchemy.orm import Session, selectinload

from app.core.enums import FindingStatus
from app.core.findings.models import (
    AuditEntry,
    FindingDetail,
    FindingFilter,
    FindingView,
    NewAuditEvent,
    SavingsGroup,
    SpendTotal,
)
from app.core.interfaces import FindingStore, SpendReader
from app.core.paging import Page
from app.db.models import AuditEvent, Finding, LineItem
from app.db.types import UTCDateTime, decimal_type

# Filter field -> SQL condition (only filters that are set are applied; no if/else per field).
_CONDITIONS: Mapping[str, Callable[[Any], ColumnElement[bool]]] = {  # reason: values are typed per field
    "provider": lambda value: Finding.provider == value,
    "rule_id": lambda value: Finding.rule_id == value,
    "status": lambda value: Finding.status == value,
    "confidence": lambda value: Finding.confidence == value,
    "min_savings": lambda value: Finding.est_monthly_savings >= value,
}


def _conditions(filters: FindingFilter) -> list[ColumnElement[bool]]:
    values = {name: getattr(filters, name) for name in _CONDITIONS}
    return [_CONDITIONS[name](value) for name, value in values.items() if value is not None]


def _view(finding: Finding) -> FindingView:
    return FindingView(
        id=finding.id,
        rule_id=finding.rule_id,
        provider=finding.provider,
        resource_id=finding.resource_id,
        resource_type=finding.resource_type,
        region=finding.region,
        currency=finding.currency,
        est_monthly_savings=finding.est_monthly_savings,
        confidence=finding.confidence,
        evidence=tuple(finding.evidence),
        status=finding.status,
        created_at=finding.created_at,
        updated_at=finding.updated_at,
    )


def _entry(event: AuditEvent) -> AuditEntry:
    return AuditEntry(
        id=event.id,
        finding_id=event.finding_id,
        action=event.action,
        from_status=event.from_status,
        to_status=event.to_status,
        actor=event.actor,
        note=event.note,
        at=event.at,
    )


class SqlFindingStore:
    """`FindingStore` backed by `findings` and `audit_events`."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, finding_id: int) -> FindingDetail | None:
        """Finding plus audit trail (two queries, no N+1)."""
        statement = select(Finding).where(Finding.id == finding_id).options(selectinload(Finding.audit_events))
        finding = self._session.scalars(statement.execution_options(populate_existing=True)).one_or_none()
        if finding is None:
            return None
        events = sorted(finding.audit_events, key=lambda event: (event.at, event.id))
        return FindingDetail(_view(finding), tuple(_entry(event) for event in events))

    def list_page(self, filters: FindingFilter, limit: int, offset: int) -> Page[FindingView]:
        """Filtered page, largest savings first, plus a COUNT."""
        conditions = _conditions(filters)
        total = self._session.scalar(select(func.count()).select_from(Finding).where(*conditions)) or 0
        statement = (
            select(Finding)
            .where(*conditions)
            .order_by(Finding.est_monthly_savings.desc(), Finding.id)
            .limit(limit)
            .offset(offset)
        )
        return Page(tuple(_view(row) for row in self._session.scalars(statement)), total, limit, offset)

    def set_status(
        self, finding_id: int, allowed_from: frozenset[FindingStatus], to_status: FindingStatus, now: datetime
    ) -> bool:
        """Conditional update: guards against a concurrent change between read and write."""
        statement = (
            update(Finding)
            .where(Finding.id == finding_id, Finding.status.in_(allowed_from))
            .values(status=to_status, updated_at=now)
        )
        return bool(self._session.execute(statement).rowcount)  # type: ignore[attr-defined]  # reason: DML result is a CursorResult

    def add_audit_event(self, event: NewAuditEvent) -> None:
        """Append an audit row (never updated or deleted)."""
        self._session.add(
            AuditEvent(
                finding_id=event.finding_id,
                action=event.action.value,
                from_status=event.from_status,
                to_status=event.to_status,
                actor=event.actor,
                note=event.note,
                at=event.at,
            )
        )
        self._session.flush()

    def savings_groups(self) -> list[SavingsGroup]:
        """One GROUP BY over findings."""
        keys = (Finding.currency, Finding.status, Finding.rule_id, Finding.provider, Finding.region)
        statement = select(
            *keys, func.count(), type_coerce(func.sum(Finding.est_monthly_savings), decimal_type())
        ).group_by(*keys)
        return [SavingsGroup(*row) for row in self._session.execute(statement)]


class SqlSpendReader:
    """`SpendReader` over `line_items`."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def spend_by_currency(self) -> list[SpendTotal]:
        """One GROUP BY currency over line items."""
        statement = select(
            LineItem.currency,
            type_coerce(func.sum(LineItem.billed_cost), decimal_type()),
            type_coerce(func.min(LineItem.charge_period_start), UTCDateTime()),
            type_coerce(func.max(LineItem.charge_period_start), UTCDateTime()),
        ).group_by(LineItem.currency)
        return [SpendTotal(*row) for row in self._session.execute(statement)]


class SqlWorkflowRepositories:
    """Workflow repositories sharing one session (one transaction)."""

    def __init__(self, session: Session) -> None:
        self._findings = SqlFindingStore(session)
        self._spend = SqlSpendReader(session)

    @property
    def findings(self) -> FindingStore:
        """Findings and audit trail."""
        return self._findings

    @property
    def spend(self) -> SpendReader:
        """Spend aggregates."""
        return self._spend
