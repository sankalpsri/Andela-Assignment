"""UploadService end to end on a temporary database with the generated sample files."""

import pytest
from sqlalchemy import func, select

from app.core.enums import Provider, UploadKind
from app.core.errors import ConflictError, PayloadTooLargeError, ValidationError
from app.core.ingestion.models import UploadRequest
from app.core.ingestion.service import UploadService
from app.db.database import Database
from app.db.models import InventoryItem, LineItem, Metric, Upload
from tests.conftest import SAMPLE_DIR

SAMPLES = [
    ("aws_billing.csv", UploadKind.BILLING, "aws_cur_legacy", Provider.AWS, 2405, 4),
    ("aws_billing.json", UploadKind.BILLING, "aws_cur_legacy", Provider.AWS, 2405, 4),
    ("azure_billing.csv", UploadKind.BILLING, "azure_cost_details_csv", Provider.AZURE, 1080, 0),
    ("azure_billing.json", UploadKind.BILLING, "azure_usage_details_json", Provider.AZURE, 1080, 0),
    ("aws_inventory.json", UploadKind.INVENTORY, "aws_describe_volumes", Provider.AWS, 7, 0),
    ("azure_inventory.json", UploadKind.INVENTORY, "azure_disk_list", Provider.AZURE, 4, 0),
    ("metrics.csv", UploadKind.METRICS, "metrics_generic", None, 6, 0),
]


def _request(name: str, kind: UploadKind, provider: Provider | None = None) -> UploadRequest:
    return UploadRequest(name, (SAMPLE_DIR / name).read_bytes(), kind, provider)


def _count(database: Database, model: type) -> int:
    with database.session_scope() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


@pytest.mark.parametrize(("name", "kind", "fmt", "provider", "accepted", "skipped"), SAMPLES)
def test_every_sample_is_detected_and_counted(
    upload_service: UploadService,
    name: str,
    kind: UploadKind,
    fmt: str,
    provider: Provider | None,
    accepted: int,
    skipped: int,
) -> None:
    report = upload_service.ingest(_request(name, kind))
    assert (report.source_format, report.upload.provider) == (fmt, provider)
    assert (report.accepted_rows, report.skipped_rows, report.rejected_rows) == (accepted, skipped, 0)
    assert report.upload.row_count == accepted


def test_duplicate_file_is_rejected_and_nothing_is_stored_twice(
    upload_service: UploadService, database: Database
) -> None:
    upload_service.ingest(_request("metrics.csv", UploadKind.METRICS))
    with pytest.raises(ConflictError, match="already uploaded"):
        upload_service.ingest(_request("metrics.csv", UploadKind.METRICS))
    assert _count(database, Upload) == 1


def test_overlapping_exports_do_not_duplicate_line_items(upload_service: UploadService, database: Database) -> None:
    upload_service.ingest(_request("aws_billing.csv", UploadKind.BILLING))
    upload_service.ingest(_request("aws_billing.json", UploadKind.BILLING))  # same data, different file (R6)
    assert _count(database, LineItem) == 2405
    with database.session_scope() as session:
        assert set(session.scalars(select(LineItem.upload_id).distinct())) == {2}  # latest upload wins


def test_azure_ids_join_across_billing_inventory_and_metrics(upload_service: UploadService, database: Database) -> None:
    for name, kind in [
        ("azure_billing.csv", UploadKind.BILLING),
        ("azure_inventory.json", UploadKind.INVENTORY),
        ("metrics.csv", UploadKind.METRICS),
    ]:
        upload_service.ingest(_request(name, kind))
    with database.session_scope() as session:
        billed = set(session.scalars(select(LineItem.resource_id)))
        inventory = set(session.scalars(select(InventoryItem.resource_id)))
        metrics = {m for m in session.scalars(select(Metric.resource_id)) if m.startswith("/subscriptions")}
    assert inventory <= billed and metrics <= billed and len(metrics) == 2


def test_bad_rows_are_rejected_with_samples_and_good_rows_kept(upload_service: UploadService) -> None:
    content = b"provider,resource_id,avg_cpu_pct,period_days\naws,i-1,2.5,30\naws,i-2,abc,30\ngcp,i-3,1,30\n"
    report = upload_service.ingest(UploadRequest("m.csv", content, UploadKind.METRICS, None))
    assert (report.accepted_rows, report.rejected_rows) == (1, 2)
    assert [(r.row_number, r.reason.split(":")[0]) for r in report.rejected_samples] == [
        (2, "avg_cpu_pct"),
        (3, "provider"),
    ]


@pytest.mark.parametrize(
    ("request_", "error"),
    [
        (UploadRequest("e.csv", b"a,b\n", UploadKind.METRICS, None), ValidationError),
        (UploadRequest("x.txt", b"a", UploadKind.METRICS, None), ValidationError),
        (UploadRequest("", b"a", UploadKind.METRICS, None), ValidationError),
        (UploadRequest("big.csv", b"x" * (51 * 1024 * 1024), UploadKind.METRICS, None), PayloadTooLargeError),
    ],
)
def test_invalid_requests(
    upload_service: UploadService, database: Database, request_: UploadRequest, error: type[Exception]
) -> None:
    with pytest.raises(error):
        upload_service.ingest(request_)
    assert _count(database, Upload) == 0


def test_malformed_file_rolls_back_everything(upload_service: UploadService, database: Database) -> None:
    content = b"provider,resource_id,avg_cpu_pct,period_days\naws,i-1,2.5,30\n" + b"\xff\xfe,bad\n"
    with pytest.raises(ValidationError, match="malformed CSV"):
        upload_service.ingest(UploadRequest("m.csv", content, UploadKind.METRICS, None))
    assert _count(database, Upload) == 0 and _count(database, Metric) == 0


def test_get_and_list(upload_service: UploadService) -> None:
    first = upload_service.ingest(_request("metrics.csv", UploadKind.METRICS)).upload
    second = upload_service.ingest(_request("aws_inventory.json", UploadKind.INVENTORY)).upload
    page = upload_service.list_page(limit=1, offset=0)
    assert page.total == 2 and [u.id for u in page.items] == [second.id]
    assert upload_service.get(first.id).filename == "metrics.csv"
