"""AnalysisService on a temporary database loaded with the generated sample files."""

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, update

from app.bootstrap import build_analysis_service
from app.config.settings import Settings
from app.core.enums import FindingStatus, UploadKind
from app.core.ingestion.models import UploadRequest
from app.core.ingestion.service import UploadService
from app.core.rules.service import AnalysisService
from app.core.rules.settings_service import RuleSettingsService
from app.db.database import Database
from app.db.models import Finding
from app.db.rule_repositories import SqlRuleOverrideStore
from app.db.unit_of_work import SqlUnitOfWork
from tests.conftest import SAMPLE_DIR
from tests.factories import FixedClock

CLOCK = FixedClock(datetime(2026, 12, 6, 9, tzinfo=UTC))
SAMPLES = [
    ("aws_billing.csv", UploadKind.BILLING),
    ("azure_billing.json", UploadKind.BILLING),
    ("aws_inventory.json", UploadKind.INVENTORY),
    ("azure_inventory.json", UploadKind.INVENTORY),
    ("metrics.csv", UploadKind.METRICS),
]
EXPECTED = json.loads((SAMPLE_DIR / "expected_findings.json").read_text(encoding="utf-8"))


@pytest.fixture
def rule_settings(settings: Settings, database: Database) -> RuleSettingsService:
    return RuleSettingsService(SqlUnitOfWork(database, SqlRuleOverrideStore), settings.rules, CLOCK)


@pytest.fixture
def analysis(settings: Settings, database: Database, rule_settings: RuleSettingsService) -> AnalysisService:
    return build_analysis_service(settings, database, rule_settings, CLOCK)


@pytest.fixture
def loaded(upload_service: UploadService) -> None:
    for name, kind in SAMPLES:
        upload_service.ingest(UploadRequest(name, (SAMPLE_DIR / name).read_bytes(), kind, None))


def _stored(database: Database) -> dict[tuple[str, str, str], Finding]:
    with database.session_scope() as session:
        findings = list(session.scalars(select(Finding)))
        session.expunge_all()
    return {(f.rule_id, f.provider.value, f.resource_id): f for f in findings}


@pytest.mark.usefixtures("loaded")
def test_samples_produce_exactly_the_planted_findings(analysis: AnalysisService, database: Database) -> None:
    report = analysis.run()
    stored = _stored(database)
    expected = {(f["rule_id"], f["provider"], f["resource_id"]): f["confidence"] for f in EXPECTED["findings"]}
    assert {key: finding.confidence.value for key, finding in stored.items()} == expected
    decoys = {d["resource_id"] for d in EXPECTED["decoys"]}
    assert not decoys & {resource_id for _, _, resource_id in stored}
    assert (report.findings_total, report.failures, report.reference_date.isoformat()) == (13, (), "2026-11-30")
    assert report.findings_by_rule["unattached_disk"] == {"high": 5}
    assert all(f.est_monthly_savings > 0 and f.status is FindingStatus.OPEN for f in stored.values())


@pytest.mark.usefixtures("loaded")
def test_rerun_is_idempotent_and_keeps_human_decisions(analysis: AnalysisService, database: Database) -> None:
    analysis.run()
    with database.session_scope() as session:
        session.execute(update(Finding).where(Finding.rule_id == "idle_vm").values(status=FindingStatus.APPROVED))
    first = _stored(database)
    analysis.run()
    second = _stored(database)
    assert second.keys() == first.keys()
    assert [f.status for k, f in second.items() if k[0] == "idle_vm"] == [FindingStatus.APPROVED] * 3
    assert all(second[key].created_at == first[key].created_at for key in first)


def test_empty_database_gives_an_empty_report(analysis: AnalysisService) -> None:
    report = analysis.run()
    assert (report.resources_analyzed, report.findings_total) == (0, 0)
    assert report.reference_date == CLOCK.instant.date()


@pytest.mark.usefixtures("loaded")
def test_saved_rule_settings_apply_from_the_next_run(
    analysis: AnalysisService, rule_settings: RuleSettingsService
) -> None:
    rule_settings.update("old_snapshot", True, {"max_age_days": 100_000}, "ann")
    rule_settings.update("idle_public_ip", False, {}, "ann")
    report = analysis.run()
    assert "old_snapshot" not in report.findings_by_rule  # no snapshot is that old
    assert "idle_public_ip" not in report.findings_by_rule  # disabled
    assert report.findings_by_rule["unattached_disk"] == {"high": 5}
    rule_settings.reset("old_snapshot")
    rule_settings.update("idle_public_ip", True, {}, "ann")
    assert analysis.run().findings_total == 13
