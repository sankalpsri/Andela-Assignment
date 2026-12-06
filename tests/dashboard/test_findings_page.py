"""Findings page: row selection, allowed actions, reviewer name, bulk actions, paging and filters."""

import pytest
from streamlit.testing.v1 import AppTest

from dashboard.api_client import ApiError
from tests.dashboard.fakes import APPROVED, FINDING, FakeApi, findings
from tests.dashboard.test_app import _open, _texts


def _select(app: AppTest, *rows: int, version: int = 0) -> AppTest:
    """Simulate clicking table rows (AppTest cannot click a dataframe)."""
    app.session_state[f"findings_table_{version}"] = {"selection": {"rows": list(rows), "columns": [], "cells": []}}
    app.run()
    assert not app.exception, app.exception
    return app


def _as(app: AppTest, actor: str) -> AppTest:
    app.sidebar.text_input[0].set_value(actor).run()
    return app


def _keys(app: AppTest) -> list[str]:
    return [button.key for button in app.button if button.key]


def test_nothing_is_opened_until_a_row_is_selected() -> None:
    api = FakeApi()
    app = _open("Findings", api)
    assert ("list_findings", {}, 25, 0) in api.calls
    assert not any(call[0] == "get_finding" for call in api.calls)
    assert "Select a row" in app.caption[-1].value
    assert app.dataframe[0].value.columns[:3].tolist() == ["Savings / month", "Status", "Confidence"]


def test_selected_row_shows_summary_evidence_steps_and_audit() -> None:
    api = FakeApi()
    app = _select(_open("Findings", api), 0)
    assert ("get_finding", FINDING["id"]) in api.calls
    assert app.subheader[0].value == "#7 Idle VM · i-0abc"
    assert {metric.label: metric.value for metric in app.metric} == {
        "Savings / month": "70.50 USD", "Status": "Open", "Confidence": "High"
    }  # fmt: skip
    assert "aws ec2 stop-instances" in _texts(app.code)[0]
    assert [expander.label for expander in app.expander] == [
        "Remediation steps (run them from the Scripts page once approved)",
        "Audit trail",
    ]


def test_only_allowed_actions_are_offered() -> None:
    app = _select(_open("Findings", FakeApi()), 0)
    assert {"action_approve", "action_ignore"} <= set(_keys(app)) and "action_reopen" not in _keys(app)
    approved = _select(_open("Findings", FakeApi(findings=[APPROVED])), 0)
    assert "action_reopen" in _keys(approved) and "action_approve" not in _keys(approved)


def test_actions_need_a_reviewer_name() -> None:
    app = _select(_open("Findings", FakeApi()), 0)
    assert app.button(key="action_approve").disabled
    assert "Acting as" in app.warning[0].value


@pytest.mark.parametrize("action", ["approve", "ignore"])
def test_actions_send_actor_and_note_then_confirm(action: str) -> None:
    api = FakeApi()
    app = _select(_as(_open("Findings", api), "ann"), 0)
    assert not app.button(key=f"action_{action}").disabled
    assert "Recorded in the audit trail as ann." in _texts(app.caption)
    next(box for box in app.text_input if box.label == "Note (optional)").set_value("checked")
    app.button(key=f"action_{action}").click().run()
    assert ("act", FINDING["id"], action, "ann", "checked") in api.calls
    assert app.success[0].value == "Finding #7 is now approved."


def test_rejected_action_is_a_warning() -> None:
    api = FakeApi()
    api.errors["act"] = ApiError("Cannot approve a finding that is approved.", 409)
    app = _select(_as(_open("Findings", api), "ann"), 0)
    app.button(key="action_approve").click().run()
    assert _texts(app.warning) == ["Cannot approve a finding that is approved."]


def test_missing_remediation_steps_do_not_hide_the_finding() -> None:
    api = FakeApi()
    api.errors["remediation_plan"] = ApiError("No generator for aws/other", 422)
    app = _select(_open("Findings", api), 0)
    assert "No generator for aws/other" in app.info[0].value
    assert app.subheader[0].value.startswith("#7")


def test_bulk_approve_skips_findings_that_do_not_allow_it() -> None:
    api = FakeApi(findings=[FINDING, APPROVED])
    app = _select(_as(_open("Findings", api), "ann"), 0, 1)
    assert "2 findings selected" in app.markdown[-1].value or any(
        "2 findings selected" in m.value for m in app.markdown
    )
    assert {"bulk_approve", "bulk_ignore", "bulk_reopen"} <= set(_keys(app))
    next(box for box in app.text_input if box.label.startswith("Note for all")).set_value("batch")
    app.button(key="bulk_approve").click().run()
    assert [call for call in api.calls if call[0] == "act"] == [("act", 7, "approve", "ann", "batch")]
    assert app.success[0].value == "Approved 1 finding. Skipped 1 (not allowed from its status)."


def test_bulk_failures_are_counted_not_fatal() -> None:
    api = FakeApi(findings=findings(2))
    api.errors["act"] = ApiError("busy", 503)
    app = _select(_as(_open("Findings", api), "ann"), 0, 1)
    app.button(key="bulk_ignore").click().run()
    assert app.success[0].value == "Ignored 0 findings. 2 failed."


def test_previous_and_next_pages() -> None:
    api = FakeApi(findings=findings(30))
    app = _open("Findings", api)
    assert "1–25 of 30 findings" in _texts(app.caption)
    assert app.button(key="page_previous").disabled
    app.button(key="page_next").click().run()
    assert ("list_findings", {}, 25, 25) in api.calls
    assert "26–30 of 30 findings" in _texts(app.caption)
    assert app.button(key="page_next").disabled


def test_filters_show_chips_and_clear() -> None:
    api = FakeApi()
    app = _open("Findings", api)
    next(box for box in app.selectbox if box.label == "Rule").set_value("idle_vm").run()
    next(box for box in app.selectbox if box.label == "Status").set_value("approved").run()
    assert ("list_findings", {"rule_id": "idle_vm", "status": "approved"}, 25, 0) in api.calls
    assert any(":gray-badge[Rule: Idle VM]" in m.value for m in app.markdown)
    app.button(key="clear_filters").click().run()
    assert api.calls[-1] == ("list_findings", {}, 25, 0)


def test_no_findings_message() -> None:
    app = _open("Findings", FakeApi(findings=[]))
    assert app.info[0].value == "No findings match these filters."
