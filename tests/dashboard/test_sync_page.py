"""The Upload page's "Sync from cloud" section: setup steps until the API reports a configured source."""

from dashboard import presenters
from dashboard.api_client import ApiError
from dashboard.views.upload import SYNC_SETUP
from tests.dashboard.fakes import AWS_SOURCE, SYNC_REPORT, FakeApi
from tests.dashboard.test_app import _open


def _subheaders(app: object) -> list[str]:
    return [element.value for element in app.subheader]  # type: ignore[attr-defined]


def test_setup_steps_and_a_disabled_button_when_no_source_is_configured() -> None:
    api = FakeApi()
    app = _open("Upload", api)
    assert "Sync from cloud" in _subheaders(app)
    assert ("sync_sources",) in api.calls
    assert any(info.value == SYNC_SETUP for info in app.info)
    assert app.button(key="sync_now").disabled


def test_status_unavailable_when_the_api_cannot_say() -> None:
    api = FakeApi(sources=[AWS_SOURCE])
    api.errors["sync_sources"] = ApiError("Cannot reach the API. Is it running?")
    app = _open("Upload", api)
    assert "Sync from cloud" in _subheaders(app)
    assert any("unavailable" in caption.value for caption in app.caption)
    assert [button.key for button in app.button if button.key == "sync_now"] == []
    assert not app.error  # the rest of the page still works


def test_visible_and_clicking_syncs_and_reports() -> None:
    api = FakeApi(sources=[AWS_SOURCE])
    app = _open("Upload", api)
    assert "Sync from cloud" in _subheaders(app)
    assert any("aws_s3_cur (aws)" in caption.value for caption in app.caption)
    assert not any(call[0] == "sync" for call in api.calls)  # nothing runs until the click
    app.button(key="sync_now").click().run()
    assert ("sync", None, None) in api.calls
    assert app.success[0].value == "2 files (1 ingested, 1 unchanged, 0 failed) for 2026-11-01 → 2026-12-06"
    assert [w.value for w in app.warning] == ["azure_cost_details: Azure authentication failed"]
    assert "Run the analysis" in app.info[0].value


def test_presenters() -> None:
    assert presenters.source_labels([AWS_SOURCE, {"name": "azure_cost_details", "provider": "azure"}]) == (
        "aws_s3_cur (aws), azure_cost_details (azure)"
    )
    rows = presenters.sync_rows(SYNC_REPORT)
    assert rows[0] == {
        "source": "aws_s3_cur", "file": "202611/report-1.csv.gz", "status": "ingested", "rows": 120, "error": ""
    }  # fmt: skip
    assert len(rows) == 2
    assert presenters.sync_errors(SYNC_REPORT) == ["azure_cost_details: Azure authentication failed"]
