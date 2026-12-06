"""The Streamlit app, run headless with `AppTest` and a fake API injected through session state."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dashboard.api_client import ApiError
from dashboard.shell import API_SLOT, SYNC_SLOT
from tests.dashboard.fakes import FINDING, FakeApi

APP = Path(__file__).resolve().parents[2] / "dashboard" / "app.py"
TIMEOUT_S = 30  # first run imports Streamlit and the pages


def _open(page: str, api: FakeApi) -> AppTest:
    app = AppTest.from_file(str(APP), default_timeout=TIMEOUT_S)
    app.session_state[API_SLOT] = api
    app.session_state[SYNC_SLOT] = api  # FakeApi fakes both
    app.run()
    app.sidebar.radio[0].set_value(page).run()
    assert not app.exception, app.exception
    return app


def _texts(elements: object) -> list[str]:
    return [element.value for element in elements]  # type: ignore[attr-defined]


def test_sidebar_lists_every_page_and_defaults_to_overview() -> None:
    app = _open("Overview", FakeApi())
    assert app.sidebar.radio[0].options == ["Overview", "Upload", "Findings", "Scripts"]
    assert app.title[0].value == "Overview"


def test_overview_shows_status_counts_and_savings() -> None:
    app = _open("Overview", FakeApi())
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["Open"] == "10"
    assert metrics["Total spend"] == "1,234.50 USD"
    assert metrics["Approved savings / month"] == "70.50 USD"


def test_overview_without_billing_data_explains_what_to_do() -> None:
    app = _open("Overview", FakeApi(summary={"findings_by_status": {}, "currencies": []}))
    assert "Upload" in app.info[0].value


def test_api_errors_become_messages_not_stack_traces() -> None:
    api = FakeApi()
    api.errors["summary"] = ApiError("Cannot reach the API. Is it running?")
    app = _open("Overview", api)
    assert _texts(app.error) == ["Cannot reach the API. Is it running?"]


def test_upload_page_runs_the_analysis() -> None:
    api = FakeApi()
    app = _open("Upload", api)
    app.button[-1].click().run()
    assert ("run_analysis",) in api.calls
    assert "13 findings" in app.success[0].value
    assert "old_snapshot failed on snap-1" in app.warning[0].value


def test_findings_page_lists_and_details_the_selected_finding() -> None:
    api = FakeApi()
    app = _open("Findings", api)
    assert ("list_findings", {}, 25, 0) in api.calls
    assert ("get_finding", FINDING["id"]) in api.calls
    assert app.subheader[0].value == "#7 idle_vm · i-0abc (open)"
    assert "aws ec2 stop-instances" in _texts(app.code)[0]


def test_filters_are_sent_to_the_api() -> None:
    api = FakeApi()
    app = _open("Findings", api)
    status = next(box for box in app.selectbox if box.label == "Status")
    status.set_value("approved").run()
    assert ("list_findings", {"status": "approved"}, 25, 0) in api.calls


@pytest.mark.parametrize("action", ["approve", "ignore", "reopen"])
def test_actions_send_actor_and_note_then_confirm(action: str) -> None:
    api = FakeApi()
    app = _open("Findings", api)
    app.sidebar.text_input[0].set_value("ann").run()
    next(box for box in app.text_input if box.label == "Note (optional)").set_value("checked")
    app.button(key=f"action_{action}").click().run()
    assert ("act", FINDING["id"], action, "ann", "checked") in api.calls
    assert app.success[0].value == "Finding #7 is now approved."


def test_rejected_action_is_a_warning() -> None:
    api = FakeApi()
    api.errors["act"] = ApiError("Cannot approve a finding that is approved.", 409)
    app = _open("Findings", api)
    app.button(key="action_approve").click().run()
    assert _texts(app.warning) == ["Cannot approve a finding that is approved."]


def test_missing_remediation_steps_do_not_hide_the_finding() -> None:
    api = FakeApi()
    api.errors["remediation_plan"] = ApiError("No generator for aws/other", 422)
    app = _open("Findings", api)
    assert "No generator for aws/other" in app.info[0].value
    assert app.subheader[0].value.startswith("#7")


def test_no_findings_message() -> None:
    app = _open("Findings", FakeApi(findings=[]))
    assert app.info[0].value == "No findings match these filters."


@pytest.mark.parametrize("script_format", ["sh", "py"])
def test_scripts_page_prepares_the_chosen_format(script_format: str) -> None:
    api = FakeApi()
    app = _open("Scripts", api)
    next(radio for radio in app.radio if radio.label == "Format").set_value(script_format).run()
    app.button[0].click().run()
    assert ("script", script_format) in api.calls
    assert "echo dry-run" in app.code[0].value


def test_scripts_page_without_approved_findings_warns() -> None:
    api = FakeApi()
    api.errors["script"] = ApiError("No approved findings to export.", 422)
    app = _open("Scripts", api)
    app.button[0].click().run()
    assert _texts(app.warning) == ["No approved findings to export."]
