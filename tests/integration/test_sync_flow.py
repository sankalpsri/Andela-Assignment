"""Sync end to end on SQLite: fake sources serve gzipped samples through the real upload path."""

from datetime import UTC, datetime

from app.bootstrap import Container
from app.core.enums import Provider, UploadKind
from app.core.errors import ProviderError
from app.core.ingestion.models import UploadRequest
from app.core.sync.models import FileStatus, SyncLimits
from app.core.sync.service import SyncService
from tests.conftest import SAMPLE_DIR
from tests.factories import FixedClock
from tests.sync_fakes import FakeSource, gzipped_sample

NOW = datetime(2026, 12, 6, tzinfo=UTC)


def _sync_service(container: Container, *sources: FakeSource) -> SyncService:
    limits = SyncLimits(lookback_days=35, max_lookback_days=400)
    return SyncService(list(sources), container.services.uploads, FixedClock(NOW), limits)


def _sources() -> list[FakeSource]:
    aws = FakeSource("aws_s3_cur", Provider.AWS, [("cur/aws_billing.csv.gz", gzipped_sample("aws_billing.csv"))])
    azure_files = [("azure-cost-details-1.csv", (SAMPLE_DIR / "azure_billing.csv").read_bytes())]
    return [aws, FakeSource("azure_cost_details", Provider.AZURE, azure_files)]


def test_synced_billing_feeds_the_analysis_and_a_resync_is_unchanged(container: Container) -> None:
    report = _sync_service(container, *_sources()).run()
    assert [[f.status for f in source.files] for source in report.sources] == [[FileStatus.INGESTED]] * 2
    assert all(f.accepted_rows > 0 for source in report.sources for f in source.files)

    for name, kind in [("aws_inventory.json", "inventory"), ("azure_inventory.json", "inventory"),
                       ("metrics.csv", "metrics")]:  # fmt: skip
        request = UploadRequest(name, (SAMPLE_DIR / name).read_bytes(), UploadKind(kind), None)
        container.services.uploads.ingest(request)
    assert container.services.analysis.run().findings_total == 13  # same as uploading the files

    again = _sync_service(container, *_sources()).run()
    assert [[f.status for f in source.files] for source in again.sources] == [[FileStatus.UNCHANGED]] * 2


def test_a_failing_source_and_a_bad_file_do_not_stop_the_rest(container: Container) -> None:
    broken = FakeSource("azure_cost_details", Provider.AZURE, error=ProviderError("Azure report failed"))
    mixed = FakeSource(
        "aws_s3_cur",
        Provider.AWS,
        [("bad.csv.gz", b"not gzip"), ("cur/aws_billing.csv.gz", gzipped_sample("aws_billing.csv"))],
    )
    azure, aws = _sync_service(container, broken, mixed).run().sources
    assert azure.error == "Azure report failed"
    assert [f.status for f in aws.files] == [FileStatus.FAILED, FileStatus.INGESTED]
    assert aws.files[0].error is not None and "gzip" in aws.files[0].error
