"""Round-trip tests: one row per table on a temporary SQLite database, read back and validated."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import inspect, select

from app.core.enums import Confidence, FindingStatus, Provider, UploadKind
from app.core.errors import PersistenceError
from app.db.database import Database
from app.db.models import AuditEvent, Finding, InventoryItem, LineItem, Metric, Upload
from app.schemas.audit_event import AuditEventRead
from app.schemas.finding import FindingRead
from app.schemas.inventory import InventoryItemRead
from app.schemas.line_item import LineItemRead
from app.schemas.metric import MetricRead
from app.schemas.upload import UploadRead

EXPECTED_TABLES = {"uploads", "line_items", "inventory", "metrics", "findings", "audit_events", "rule_overrides"}
DISK_ID = "vol-0abc123def4567890"
PERIOD_START = datetime(2026, 11, 1, tzinfo=UTC)
CREATED_AT = datetime(2026, 6, 1, 12, 30, tzinfo=UTC)


def _seed(database: Database) -> None:
    with database.session_scope() as session:
        upload = Upload(
            provider=Provider.AWS,
            kind=UploadKind.BILLING,
            filename="cur.csv",
            row_count=1,
            file_sha256="a" * 64,
        )
        session.add(upload)
        session.flush()
        session.add_all(
            [
                LineItem(
                    upload_id=upload.id,
                    provider=Provider.AWS,
                    resource_id=DISK_ID,
                    resource_type="disk",
                    service_name="AmazonEC2",
                    region="us-east-1",
                    usage_type="EBS:VolumeUsage.gp3",
                    charge_period_start=PERIOD_START,
                    billed_cost=Decimal("0.1234567891"),
                    currency="USD",
                    usage_quantity=Decimal("3.2258064516"),
                    usage_unit="GB-Mo",
                    account_id="123456789012",
                    tags={"team": "data"},
                ),
                InventoryItem(
                    provider=Provider.AWS,
                    resource_id=DISK_ID,
                    resource_type="disk",
                    state="available",
                    attached_to=None,
                    created_at=CREATED_AT,
                    upload_id=upload.id,
                ),
                Metric(
                    provider=Provider.AWS,
                    resource_id="i-0abc123def4567890",
                    avg_cpu_pct=1.5,
                    period_days=14,
                    upload_id=upload.id,
                ),
            ]
        )
        finding = Finding(
            rule_id="unattached_disk",
            provider=Provider.AWS,
            resource_id=DISK_ID,
            resource_type="disk",
            region="us-east-1",
            est_monthly_savings=Decimal("8.00"),
            confidence=Confidence.HIGH,
            evidence=["inventory state=available", "attached_to is empty"],
        )
        session.add(finding)
        session.flush()
        session.add(
            AuditEvent(
                finding_id=finding.id,
                action="approve",
                from_status=FindingStatus.OPEN,
                to_status=FindingStatus.APPROVED,
                note="ok to delete",
                actor="alice",
            )
        )


def test_tables_are_created(database: Database) -> None:
    assert set(inspect(database.engine).get_table_names()) == EXPECTED_TABLES


def test_one_row_per_table_round_trips(database: Database) -> None:
    _seed(database)

    with database.session_scope() as session:
        upload = UploadRead.model_validate(session.scalars(select(Upload)).one())
        line = LineItemRead.model_validate(session.scalars(select(LineItem)).one())
        inventory = InventoryItemRead.model_validate(session.scalars(select(InventoryItem)).one())
        metric = MetricRead.model_validate(session.scalars(select(Metric)).one())
        finding = FindingRead.model_validate(session.scalars(select(Finding)).one())
        audit = AuditEventRead.model_validate(session.scalars(select(AuditEvent)).one())

    assert (upload.provider, upload.kind, upload.row_count) == (Provider.AWS, UploadKind.BILLING, 1)
    assert upload.uploaded_at.tzinfo is not None

    assert line.billed_cost == Decimal("0.1234567891")  # exact: no float rounding
    assert line.usage_quantity == Decimal("3.2258064516")
    assert line.charge_period_start == PERIOD_START and line.charge_period_start.tzinfo is not None
    assert line.tags == {"team": "data"}

    assert (inventory.state, inventory.attached_to, inventory.created_at) == ("available", None, CREATED_AT)
    assert (metric.avg_cpu_pct, metric.period_days) == (1.5, 14)

    assert finding.status is FindingStatus.OPEN  # default
    assert finding.confidence is Confidence.HIGH
    assert finding.est_monthly_savings == Decimal("8.00")
    assert finding.evidence == ["inventory state=available", "attached_to is empty"]
    assert finding.updated_at - finding.created_at < timedelta(seconds=5)

    expected_audit = (finding.id, "approve", "alice", "ok to delete", FindingStatus.OPEN, FindingStatus.APPROVED)
    assert (audit.finding_id, audit.action, audit.actor, audit.note, audit.from_status, audit.to_status) == (
        expected_audit
    )


def test_enums_are_stored_as_their_values(database: Database) -> None:
    _seed(database)
    with database.engine.connect() as conn:
        stored = conn.exec_driver_sql("SELECT confidence, status FROM findings").one()
    assert tuple(stored) == ("high", "open")


def test_line_item_natural_key_is_unique(database: Database) -> None:
    _seed(database)
    with pytest.raises(PersistenceError), database.session_scope() as session:
        original = session.scalars(select(LineItem)).one()
        session.add(
            LineItem(
                upload_id=original.upload_id,
                provider=original.provider,
                resource_id=original.resource_id,
                resource_type=original.resource_type,
                service_name=original.service_name,
                usage_type=original.usage_type,
                charge_period_start=original.charge_period_start,
                billed_cost=Decimal("1"),
                currency="USD",
            )
        )


def test_naive_datetime_is_rejected(database: Database) -> None:
    with pytest.raises(PersistenceError), database.session_scope() as session:
        session.add(
            Upload(
                provider=Provider.AZURE,
                kind=UploadKind.METRICS,
                filename="m.csv",
                file_sha256="b" * 64,
                uploaded_at=datetime(2026, 1, 1),  # naive
            )
        )


def test_failed_unit_of_work_is_rolled_back(database: Database) -> None:
    with pytest.raises(PersistenceError), database.session_scope() as session:
        session.add(Metric(provider=Provider.AWS, resource_id="i-1", avg_cpu_pct=150.0, period_days=7))
    with database.session_scope() as session:
        assert session.scalars(select(Metric)).all() == []


def test_mixed_provider_upload_has_no_provider(database: Database) -> None:
    with database.session_scope() as session:
        session.add(Upload(provider=None, kind=UploadKind.METRICS, filename="metrics.csv", file_sha256="c" * 64))
    with database.session_scope() as session:
        stored = UploadRead.model_validate(session.scalars(select(Upload)).one())
    assert stored.provider is None and stored.kind is UploadKind.METRICS
