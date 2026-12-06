"""`SyncService`: source selection, window, idempotency and per-source / per-file isolation."""

from datetime import UTC, date, datetime

import pytest

from app.core.enums import Provider
from app.core.errors import ConflictError, PayloadTooLargeError, ProviderError, ProviderTimeoutError, ValidationError
from app.core.ingestion.models import UploadReport, UploadRequest
from app.core.sync.models import FileStatus, SyncLimits
from app.core.sync.service import SyncService
from tests.factories import FixedClock
from tests.sync_fakes import FakeSource

NOW = datetime(2026, 12, 6, 9, 30, tzinfo=UTC)
LIMITS = SyncLimits(lookback_days=35, max_lookback_days=400)


class FakeIngestor:
    """Ingests by name: `dup*` → conflict, `big*` → too large, else accepts 10 rows."""

    def __init__(self) -> None:
        self.requests: list[UploadRequest] = []

    def ingest(self, request: UploadRequest) -> UploadReport:
        self.requests.append(request)
        if request.filename.startswith("dup"):
            raise ConflictError("already uploaded")
        if request.filename.startswith("big"):
            raise PayloadTooLargeError("file exceeds the limit")
        return UploadReport(None, "aws_cur_legacy", 10, 0, 0, ())  # type: ignore[arg-type]  # summary unused here


def _service(*sources: FakeSource) -> tuple[SyncService, FakeIngestor]:
    ingestor = FakeIngestor()
    return SyncService(list(sources), ingestor, FixedClock(NOW), LIMITS), ingestor


def test_no_configured_source_is_a_validation_error() -> None:
    service, _ = _service()
    assert service.sources() == []
    with pytest.raises(ValidationError, match="no sync sources are configured"):
        service.run()


def test_window_defaults_to_the_configured_lookback() -> None:
    source = FakeSource("aws_s3_cur", Provider.AWS)
    service, _ = _service(source)
    report = service.run()
    assert (report.window.start, report.window.end) == (date(2026, 11, 1), date(2026, 12, 6))
    assert source.windows == [report.window]


@pytest.mark.parametrize("lookback", [0, 401])
def test_lookback_out_of_range_is_rejected(lookback: int) -> None:
    service, _ = _service(FakeSource("aws_s3_cur", Provider.AWS))
    with pytest.raises(ValidationError, match="lookback_days"):
        service.run(lookback_days=lookback)


def test_unknown_source_names_are_rejected() -> None:
    service, _ = _service(FakeSource("aws_s3_cur", Provider.AWS))
    with pytest.raises(ValidationError, match="unknown sync sources"):
        service.run(["gcp_billing"])


def test_each_file_gets_its_own_outcome() -> None:
    files = [("new.csv", b"x"), ("dup.csv", b"y"), ("big.csv.gz", b"z")]
    service, ingestor = _service(FakeSource("aws_s3_cur", Provider.AWS, files))
    (outcome,) = service.run().sources
    assert [(f.name, f.status, f.accepted_rows) for f in outcome.files] == [
        ("new.csv", FileStatus.INGESTED, 10),
        ("dup.csv", FileStatus.UNCHANGED, 0),
        ("big.csv.gz", FileStatus.FAILED, 0),
    ]
    assert outcome.files[2].error == "file exceeds the limit"
    assert outcome.error is None
    assert {request.provider for request in ingestor.requests} == {Provider.AWS}


def test_a_failing_source_does_not_stop_the_others() -> None:
    broken = FakeSource("azure_cost_details", Provider.AZURE, [("part.csv", b"x")], ProviderTimeoutError("timed out"))
    healthy = FakeSource("aws_s3_cur", Provider.AWS, [("new.csv", b"x")])
    service, _ = _service(broken, healthy)
    azure, aws = service.run().sources
    assert (azure.error, [f.status for f in azure.files]) == ("timed out", [FileStatus.INGESTED])
    assert (aws.error, [f.status for f in aws.files]) == (None, [FileStatus.INGESTED])


def test_only_selected_sources_run_once_each() -> None:
    aws = FakeSource("aws_s3_cur", Provider.AWS)
    azure = FakeSource("azure_cost_details", Provider.AZURE, error=ProviderError("denied"))
    service, _ = _service(aws, azure)
    report = service.run(["aws_s3_cur", "aws_s3_cur"], lookback_days=3)
    assert [outcome.source for outcome in report.sources] == ["aws_s3_cur"]
    assert azure.windows == []


def test_close_closes_every_source() -> None:
    sources = [FakeSource("aws_s3_cur", Provider.AWS), FakeSource("azure_cost_details", Provider.AZURE)]
    service, _ = _service(*sources)
    service.close()
    assert all(source.is_closed for source in sources)
