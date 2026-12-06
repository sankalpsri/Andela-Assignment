"""The Streamlit app, run headless with `AppTest` and a fake API injected through session state."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dashboard.api_client import ApiError
from dashboard.shell import API_SLOT, DATA_SLOT, NAV_SLOT, RULES_SLOT, SYNC_SLOT
from tests.dashboard.fakes import APPROVED, SUMMARY, FakeApi

APP = Path(__file__).resolve().parents[2] / "dashboard" / "app.py"
TIMEOUT_S = 30  # first run imports Streamlit and the pages


def _open(page: str, api: FakeApi) -> AppTest:
    app = AppTest.from_file(str(APP), default_timeout=TIMEOUT_S)
    for slot in (API_SLOT, DATA_SLOT, SYNC_SLOT, RULES_SLOT):
        app.session_state[slot] = api  # FakeApi fakes every client
    app.session_state[NAV_SLOT] = page.lower()
    app.run()
    assert not app.exception, app.exception
    assert app.title[0].value == page
    return app


def _texts(elements: object) -> list[str]:
    return [element.value for element in elements]  # type: ignore[attr-defined]


def test_without_a_requested_page_the_overview_opens() -> None:
    app = AppTest.from_file(str(APP), default_timeout=TIMEOUT_S)
    for slot in (API_SLOT, DATA_SLOT, SYNC_SLOT, RULES_SLOT):
        app.session_state[slot] = FakeApi()
    app.run()
    assert app.title[0].value == "Overview"


@pytest.mark.parametrize("page", ["Overview", "Upload", "Findings", "Scripts", "Rules"])
def test_every_page_has_its_own_url_path(page: str) -> None:
    _open(page, FakeApi())


def test_sidebar_shows_the_api_status() -> None:
    assert ":green-badge[API connected]" in _texts(_open("Overview", FakeApi()).sidebar.markdown)
    api = FakeApi()
    api.errors["health"] = ApiError("Cannot reach the API. Is it running?")
    assert ":red-badge[API unreachable]" in _texts(_open("Overview", api).sidebar.markdown)


def test_menu_counts_come_from_the_summary_and_survive_an_api_error() -> None:
    from dashboard import shell

    assert [spec.count_status for spec in shell.PAGES] == [None, None, "open", "approved", None]
    api = FakeApi()
    api.errors["summary"] = ApiError("down")
    _open("Upload", api)  # the menu falls back to plain titles; the page still renders


def test_overview_shows_status_counts_and_savings() -> None:
    app = _open("Overview", FakeApi())
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["Open"] == "10"
    assert metrics["Total spend"] == "1,234.50 USD"
    assert metrics["Approved savings / month"] == "70.50 USD"


def test_overview_without_billing_data_explains_what_to_do() -> None:
    app = _open("Overview", FakeApi(summary={"findings_by_status": {}, "currencies": []}))
    assert "Upload" in app.info[0].value
    app.button(key="go_upload").click().run()
    assert app.title[0].value == "Upload"


def test_overview_headline_progress_and_next_step() -> None:
    app = _open("Overview", FakeApi())
    assert "## You could save 300.00 USD/month" in _texts(app.markdown)
    assert app.info[0].value == "10 findings are waiting for review."
    app.button(key="next_step").click().run()
    assert app.title[0].value == "Findings"
    assert app.session_state["filter_status"] == "open"


def test_clicking_a_chart_bar_opens_findings_filtered_to_it() -> None:
    app = _open("Overview", FakeApi())
    app.session_state["chart_rule_USD"] = {"selection": {"pick": [{"key": "idle_vm"}]}}
    app.run()
    assert not app.exception, app.exception
    assert app.title[0].value == "Findings"
    assert app.session_state["filter_rule"] == "idle_vm"
    assert app.session_state["filter_status"] == "(any)"


def test_overview_when_everything_is_reviewed() -> None:
    summary = {**SUMMARY, "findings_by_status": {"ignored": 3}}
    app = _open("Overview", FakeApi(summary=summary))
    assert "All findings are reviewed." in _texts(app.success)


def test_api_errors_become_messages_not_stack_traces() -> None:
    api = FakeApi()
    api.errors["summary"] = ApiError("Cannot reach the API. Is it running?")
    app = _open("Overview", api)
    assert _texts(app.error) == ["Cannot reach the API. Is it running?"]


def test_upload_page_runs_the_analysis() -> None:
    api = FakeApi()
    app = _open("Upload", api)
    app.button(key="run_analysis").click().run()
    assert ("run_analysis",) in api.calls
    assert "13 findings" in app.success[0].value
    assert "old_snapshot failed on snap-1" in app.warning[0].value


def test_upload_page_lists_recent_uploads() -> None:
    api = FakeApi()
    app = _open("Upload", api)
    assert ("list_uploads", 10) in api.calls
    assert app.dataframe[-1].value["File"].tolist() == ["aws_billing.csv"]
    assert "Showing the newest 1 of 1 uploads." in _texts(app.caption)


def test_upload_page_without_uploads_says_so() -> None:
    api = FakeApi()
    api.uploads = []
    assert "Nothing imported yet." in _texts(_open("Upload", api).caption)


@pytest.mark.parametrize("script_format", ["sh", "py"])
def test_scripts_page_shows_what_is_exported_and_offers_the_download(script_format: str) -> None:
    api = FakeApi(findings=[APPROVED])
    app = _open("Scripts", api)
    assert "Dry-run by default" in app.warning[0].value
    assert ("list_findings", {"status": "approved"}, 25, 0) in api.calls
    assert app.dataframe[0].value["Finding"].str.startswith(f"#{APPROVED['id']} ").all()
    radio = next(radio for radio in app.radio if radio.label == "Format")
    assert radio.options == ["Bash script (.sh)", "Python script (.py)"]
    radio.set_value(script_format).run()
    assert ("script", script_format) in api.calls
    assert "echo dry-run" in app.code[0].value


def test_scripts_page_without_approved_findings_points_to_findings() -> None:
    summary = {**SUMMARY, "findings_by_status": {"open": 3}}
    api = FakeApi(summary=summary)
    app = _open("Scripts", api)
    assert "No approved findings yet" in app.info[0].value
    assert not any(call[0] == "script" for call in api.calls)
    app.button(key="go_findings").click().run()
    assert app.title[0].value == "Findings"
