"""RemediationService on the analyzed samples."""

import pytest
from sqlalchemy import update

from app.bootstrap import Container
from app.core.enums import FindingAction, FindingStatus, ScriptFormat, UploadKind
from app.core.errors import NotFoundError, RemediationError, ValidationError
from app.core.findings.models import FindingFilter
from app.core.ingestion.models import UploadRequest
from app.db.models import Finding
from tests.conftest import SAMPLE_DIR, SAMPLE_UPLOADS


@pytest.fixture
def analyzed(container: Container) -> Container:
    for name, kind in SAMPLE_UPLOADS:
        content = (SAMPLE_DIR / name).read_bytes()
        container.services.uploads.ingest(UploadRequest(name, content, UploadKind(kind), None))
    container.services.analysis.run()
    return container


def _approve_all(container: Container) -> list[int]:
    ids = [item.id for item in container.services.findings.list_page(FindingFilter(), 50, 0).items]
    for finding_id in ids:
        container.services.findings.apply(finding_id, FindingAction.APPROVE, "alice", None)
    return ids


def test_every_sample_finding_has_a_plan(analyzed: Container) -> None:
    for item in analyzed.services.findings.list_page(FindingFilter(), 50, 0).items:
        plan = analyzed.services.remediation.plan(item.id)
        assert plan.steps and plan.resource_id == item.resource_id


def test_script_contains_only_approved_findings(analyzed: Container) -> None:
    with pytest.raises(ValidationError, match="no approved findings"):
        analyzed.services.remediation.script(ScriptFormat.SH)
    first, second, *_ = [i.id for i in analyzed.services.findings.list_page(FindingFilter(), 50, 0).items]
    analyzed.services.findings.apply(first, FindingAction.APPROVE, "alice", None)
    script = analyzed.services.remediation.script(ScriptFormat.SH)
    assert f"--- Finding #{first}:" in script.content and f"--- Finding #{second}:" not in script.content
    assert script.filename.startswith("cco-remediation-") and script.filename.endswith(".sh")


def test_full_export_in_both_formats(analyzed: Container) -> None:
    ids = _approve_all(analyzed)
    for script_format in ScriptFormat:
        script = analyzed.services.remediation.script(script_format)
        assert all(f"--- Finding #{finding_id}:" in script.content for finding_id in ids)
        assert "Skipped:" not in script.content
    compile(analyzed.services.remediation.script(ScriptFormat.PY).content, "export.py", "exec")


def test_tampered_resource_id_is_skipped_not_exported(analyzed: Container) -> None:
    ids = _approve_all(analyzed)
    with analyzed.database.session_scope() as session:
        session.execute(update(Finding).where(Finding.id == ids[0]).values(resource_id="vol-1; rm -rf /"))
    script = analyzed.services.remediation.script(ScriptFormat.SH).content
    assert "rm -rf" not in script
    assert f"#   #{ids[0]}: finding {ids[0]}: resource ID is not a valid" in script
    with pytest.raises(RemediationError):
        analyzed.services.remediation.plan(ids[0])


def test_nothing_exportable(analyzed: Container) -> None:
    ids = _approve_all(analyzed)
    with analyzed.database.session_scope() as session:
        session.execute(update(Finding).values(resource_type="other"))
    with pytest.raises(ValidationError, match=f"none of the {len(ids)} approved findings"):
        analyzed.services.remediation.script(ScriptFormat.PY)
    assert all(
        f.status is FindingStatus.APPROVED for f in analyzed.services.findings.list_page(FindingFilter(), 50, 0).items
    )


def test_unknown_finding(analyzed: Container) -> None:
    with pytest.raises(NotFoundError):
        analyzed.services.remediation.plan(99999)
