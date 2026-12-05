"""FindingService and SummaryService against in-memory fakes of the workflow ports."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.config.settings import Settings
from app.core.enums import Confidence, FindingAction, FindingStatus, Provider
from app.core.errors import ConflictError, NotFoundError
from app.core.findings.models import (
    FindingDetail,
    FindingFilter,
    FindingView,
    NewAuditEvent,
    SavingsGroup,
    SpendTotal,
)
from app.core.findings.service import FindingService
from app.core.findings.summary import SummaryService
from app.core.paging import Page
from tests.factories import FixedClock

NOW = datetime(2026, 12, 6, 10, tzinfo=UTC)
CLOCK = FixedClock(NOW)


def _view(status: FindingStatus = FindingStatus.OPEN) -> FindingView:
    return FindingView(
        1, "idle_vm", Provider.AWS, "i-1", "vm", "us-east-1", "USD", Decimal(10), Confidence.HIGH, (), status, NOW, NOW
    )


@dataclass
class FakeStore:
    finding: FindingView | None = field(default_factory=_view)
    lose_race: bool = False
    events: list[NewAuditEvent] = field(default_factory=list)
    groups: list[SavingsGroup] = field(default_factory=list)

    def get(self, finding_id: int) -> FindingDetail | None:
        return None if self.finding is None else FindingDetail(self.finding, ())

    def list_page(self, filters: FindingFilter, limit: int, offset: int) -> Page[FindingView]:
        return Page((), 0, limit, offset)

    def set_status(
        self, finding_id: int, allowed_from: frozenset[FindingStatus], to_status: FindingStatus, now: datetime
    ) -> bool:
        if self.lose_race or self.finding is None:
            return False
        self.finding = replace(self.finding, status=to_status, updated_at=now)
        return True

    def add_audit_event(self, event: NewAuditEvent) -> None:
        self.events.append(event)

    def savings_groups(self) -> list[SavingsGroup]:
        return self.groups


@dataclass
class FakeSpend:
    totals: list[SpendTotal] = field(default_factory=list)

    def spend_by_currency(self) -> list[SpendTotal]:
        return self.totals


@dataclass
class FakeRepositories:
    findings: FakeStore = field(default_factory=FakeStore)
    spend: FakeSpend = field(default_factory=FakeSpend)


@dataclass
class FakeUnitOfWork:
    repositories: FakeRepositories = field(default_factory=FakeRepositories)

    @contextmanager
    def __call__(self) -> Iterator[FakeRepositories]:
        yield self.repositories


def _service(uow: FakeUnitOfWork) -> FindingService:
    return FindingService(uow, Settings(_env_file=None).findings.transitions, CLOCK)


def test_apply_changes_status_and_records_before_and_after() -> None:
    uow = FakeUnitOfWork()
    detail = _service(uow).apply(1, FindingAction.APPROVE, "alice", "ok")
    assert detail.finding.status is FindingStatus.APPROVED
    assert uow.repositories.findings.events == [
        NewAuditEvent(1, FindingAction.APPROVE, FindingStatus.OPEN, FindingStatus.APPROVED, "alice", "ok", NOW)
    ]


@pytest.mark.parametrize(
    ("status", "action"),
    [
        (FindingStatus.APPROVED, FindingAction.APPROVE),
        (FindingStatus.APPROVED, FindingAction.IGNORE),
        (FindingStatus.IGNORED, FindingAction.APPROVE),
        (FindingStatus.OPEN, FindingAction.REOPEN),
    ],
)
def test_disallowed_transitions_conflict_and_write_nothing(status: FindingStatus, action: FindingAction) -> None:
    uow = FakeUnitOfWork(FakeRepositories(FakeStore(_view(status))))
    with pytest.raises(ConflictError, match=f"cannot {action.value}"):
        _service(uow).apply(1, action, "alice", None)
    assert uow.repositories.findings.events == []


def test_concurrent_change_is_a_conflict() -> None:
    uow = FakeUnitOfWork(FakeRepositories(FakeStore(lose_race=True)))
    with pytest.raises(ConflictError):
        _service(uow).apply(1, FindingAction.IGNORE, "alice", None)
    assert uow.repositories.findings.events == []


def test_unknown_finding_is_not_found() -> None:
    uow = FakeUnitOfWork(FakeRepositories(FakeStore(finding=None)))
    with pytest.raises(NotFoundError):
        _service(uow).get(1)
    with pytest.raises(NotFoundError):
        _service(uow).apply(1, FindingAction.APPROVE, "alice", None)


def _group(status: FindingStatus, savings: str, rule: str = "idle_vm", **kw: object) -> SavingsGroup:
    values: dict[str, object] = {"currency": "USD", "provider": Provider.AWS, "region": "us-east-1", "findings": 1}
    values.update(kw)
    return SavingsGroup(status=status, rule_id=rule, monthly_savings=Decimal(savings), **values)  # type: ignore[arg-type]


def test_summary_per_currency_with_breakdowns() -> None:
    groups = [
        _group(FindingStatus.OPEN, "10", findings=2),
        _group(FindingStatus.APPROVED, "5", rule="old_snapshot", provider=Provider.AZURE, region=None),
        _group(FindingStatus.IGNORED, "100"),
        _group(FindingStatus.OPEN, "7", currency="EUR"),
        _group(FindingStatus.OPEN, "0", currency=None),  # inventory-only finding
    ]
    spend = [SpendTotal("USD", Decimal("1000"), NOW, NOW)]
    uow = FakeUnitOfWork(FakeRepositories(FakeStore(groups=groups), FakeSpend(spend)))
    summary = SummaryService(uow, Settings(_env_file=None).summary).summary()

    assert summary.findings_by_status == {FindingStatus.OPEN: 4, FindingStatus.APPROVED: 1, FindingStatus.IGNORED: 1}
    eur, usd = summary.currencies
    assert (usd.currency, usd.total_spend, usd.potential_monthly_savings, usd.approved_monthly_savings) == (
        "USD",
        Decimal(1000),
        Decimal(15),
        Decimal(5),
    )
    assert [(b.key, b.findings, b.monthly_savings) for b in usd.breakdowns["rule"]] == [
        ("idle_vm", 2, Decimal(10)),
        ("old_snapshot", 1, Decimal(5)),
    ]
    assert [b.key for b in usd.breakdowns["provider"]] == ["aws", "azure"]
    assert [b.key for b in usd.breakdowns["region"]] == ["us-east-1", None]
    assert (eur.total_spend, eur.period_start, eur.potential_monthly_savings) == (Decimal(0), None, Decimal(7))


def test_empty_summary() -> None:
    summary = SummaryService(FakeUnitOfWork(), Settings(_env_file=None).summary).summary()
    assert summary.currencies == () and set(summary.findings_by_status.values()) == {0}
