"""Findings workflow and summary on a database holding the analyzed samples."""

from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.bootstrap import Container
from app.core.enums import Confidence, FindingAction, FindingStatus, Provider, UploadKind
from app.core.errors import ConflictError, NotFoundError
from app.core.findings.models import FindingFilter
from app.core.ingestion.models import UploadRequest
from app.db.models import AuditEvent, LineItem
from tests.conftest import SAMPLE_DIR, SAMPLE_UPLOADS


@pytest.fixture
def analyzed(container: Container) -> Container:
    for name, kind in SAMPLE_UPLOADS:
        content = (SAMPLE_DIR / name).read_bytes()
        container.services.uploads.ingest(UploadRequest(name, content, UploadKind(kind), None))
    container.services.analysis.run()
    return container


def _first_id(container: Container, **filters: object) -> int:
    page = container.services.findings.list_page(FindingFilter(**filters), 1, 0)  # type: ignore[arg-type]
    return page.items[0].id


def test_list_filters_order_and_paging(analyzed: Container) -> None:
    findings = analyzed.services.findings
    everything = findings.list_page(FindingFilter(), 50, 0)
    savings = [item.est_monthly_savings for item in everything.items]
    assert everything.total == 13 and savings == sorted(savings, reverse=True)
    assert all(item.currency == "USD" for item in everything.items)
    assert findings.list_page(FindingFilter(rule_id="idle_vm"), 50, 0).total == 3
    assert findings.list_page(FindingFilter(provider=Provider.AZURE), 50, 0).total == 4
    assert findings.list_page(FindingFilter(confidence=Confidence.SUSPECTED), 50, 0).total == 3
    assert findings.list_page(FindingFilter(min_savings=savings[2]), 50, 0).total == 3
    second = findings.list_page(FindingFilter(), 5, 5)
    assert [i.id for i in second.items] == [i.id for i in everything.items[5:10]]


def test_approve_ignore_reopen_with_audit_trail(analyzed: Container) -> None:
    findings = analyzed.services.findings
    finding_id = _first_id(analyzed, rule_id="unattached_disk")
    findings.apply(finding_id, FindingAction.APPROVE, "alice", "snapshot first")
    with pytest.raises(ConflictError):
        findings.apply(finding_id, FindingAction.IGNORE, "bob", None)
    findings.apply(finding_id, FindingAction.REOPEN, "bob", None)
    detail = findings.apply(finding_id, FindingAction.IGNORE, "carol", "keep for audit")

    assert detail.finding.status is FindingStatus.IGNORED
    trail = [(e.action, e.from_status, e.to_status, e.actor, e.note) for e in detail.audit]
    assert trail == [
        ("approve", FindingStatus.OPEN, FindingStatus.APPROVED, "alice", "snapshot first"),
        ("reopen", FindingStatus.APPROVED, FindingStatus.OPEN, "bob", None),
        ("ignore", FindingStatus.OPEN, FindingStatus.IGNORED, "carol", "keep for audit"),
    ]


def test_reanalysis_keeps_status_and_audit(analyzed: Container) -> None:
    finding_id = _first_id(analyzed, rule_id="idle_vm")
    analyzed.services.findings.apply(finding_id, FindingAction.APPROVE, "alice", None)
    analyzed.services.analysis.run()
    detail = analyzed.services.findings.get(finding_id)
    assert detail.finding.status is FindingStatus.APPROVED and len(detail.audit) == 1


def test_unknown_finding(analyzed: Container) -> None:
    with pytest.raises(NotFoundError):
        analyzed.services.findings.get(99999)
    with pytest.raises(NotFoundError):
        analyzed.services.findings.apply(99999, FindingAction.APPROVE, "alice", None)
    with analyzed.database.session_scope() as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 0


def test_summary_on_samples(analyzed: Container) -> None:
    services = analyzed.services
    everything = services.findings.list_page(FindingFilter(), 50, 0).items
    with analyzed.database.session_scope() as session:
        spend = sum(session.scalars(select(LineItem.billed_cost)), Decimal(0))
    total_savings = sum((f.est_monthly_savings for f in everything), Decimal(0))

    (usd,) = services.summary.summary().currencies
    assert usd.currency == "USD" and abs(usd.total_spend - spend) < Decimal("0.01")
    assert abs(usd.potential_monthly_savings - total_savings) < Decimal("0.01")
    assert usd.approved_monthly_savings == 0
    assert {b.key: b.findings for b in usd.breakdowns["rule"]} == {
        "unattached_disk": 5,
        "idle_public_ip": 3,
        "idle_vm": 3,
        "old_snapshot": 2,
    }
    assert usd.period_start is not None and usd.period_start.date().isoformat() == "2026-08-03"

    approved, ignored = everything[0], everything[1]
    services.findings.apply(approved.id, FindingAction.APPROVE, "alice", None)
    services.findings.apply(ignored.id, FindingAction.IGNORE, "alice", None)
    summary = services.summary.summary()
    (usd,) = summary.currencies
    assert abs(usd.approved_monthly_savings - approved.est_monthly_savings) < Decimal("0.01")
    expected_potential = total_savings - ignored.est_monthly_savings
    assert abs(usd.potential_monthly_savings - expected_potential) < Decimal("0.01")
    assert summary.findings_by_status == {FindingStatus.OPEN: 11, FindingStatus.APPROVED: 1, FindingStatus.IGNORED: 1}
