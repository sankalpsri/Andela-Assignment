"""Rules page (customize rules) and the Execute section of the Scripts page."""

from streamlit.testing.v1 import AppTest

from dashboard import presenters
from tests.dashboard.fakes import APPROVED, EXECUTION, FakeApi
from tests.dashboard.test_app import _open, _texts


def _as(app: AppTest, actor: str) -> AppTest:
    app.sidebar.text_input[0].set_value(actor).run()
    return app


def test_rules_page_shows_each_rule_with_its_settings() -> None:
    app = _open("Rules", FakeApi())
    assert ":green-badge[Enabled]" in " ".join(_texts(app.markdown))
    assert "Configured defaults" in _texts(app.caption)
    assert "Customized by bob on 6 Dec 2026, 09:30 UTC" in _texts(app.caption)
    inputs = {number.label: number.value for number in app.number_input}
    assert inputs == {"Maximum age (days)": 90, "CPU threshold (%)": 3.0}
    assert app.number_input(key="param_old_snapshot_max_age_days").min == 1  # exclusive minimum 0 → 1
    assert "Enter your name" in app.warning[0].value
    assert all(button.disabled for button in app.button if button.key and button.key.startswith("reset_"))


def test_saving_a_rule_sends_its_values_and_confirms() -> None:
    api = FakeApi()
    app = _as(_open("Rules", api), "ann")
    app.number_input(key="param_old_snapshot_max_age_days").set_value(30)
    app.toggle(key="enabled_old_snapshot").set_value(False)
    next(button for button in app.button if button.label == "Save").click().run()
    assert ("save_rule", "old_snapshot", False, {"max_age_days": 30.0}, "ann") in api.calls
    assert app.success[0].value == "Old snapshot saved. Run the analysis to apply it."


def test_reset_and_run_analysis() -> None:
    api = FakeApi()
    app = _as(_open("Rules", api), "ann")
    assert app.button(key="reset_old_snapshot").disabled  # nothing customized
    app.button(key="reset_idle_vm").click().run()
    assert ("reset_rule", "idle_vm") in api.calls
    assert "back to its configured defaults" in app.success[0].value
    app.button(key="rules_run_analysis").click().run()
    assert ("run_analysis",) in api.calls


def test_scripts_page_lists_every_approved_finding_across_pages() -> None:
    approved = [{**APPROVED, "id": number} for number in range(1, 31)]
    api = FakeApi(findings=approved)
    app = _open("Scripts", api)
    assert len(app.dataframe[0].value) == 30
    assert [call[3] for call in api.calls if call[0] == "list_findings"] == [0, 25]


def test_execute_starts_as_a_dry_run() -> None:
    api = FakeApi(findings=[APPROVED])
    app = _as(_open("Scripts", api), "ann")
    assert app.checkbox(key="execute_dry_run").value is True
    app.button(key="execute").click().run()
    assert ("execute", [APPROVED["id"]], True, None, "ann") in api.calls
    assert app.success[-1].value.startswith("Dry run: 1 findings, 1 commands listed")


def test_live_execute_needs_the_confirmation_phrase() -> None:
    api = FakeApi(findings=[APPROVED])
    app = _as(_open("Scripts", api), "ann")
    app.checkbox(key="execute_dry_run").uncheck().run()
    assert "Live run" in app.error[0].value
    assert app.button(key="execute").disabled
    app.text_input(key="execute_confirm").set_value("execute").run()
    assert app.button(key="execute").disabled  # case matters
    app.text_input(key="execute_confirm").set_value("EXECUTE").run()
    app.button(key="execute").click().run()
    assert ("execute", [APPROVED["id"]], False, "EXECUTE", "ann") in api.calls
    assert app.warning[-1].value == "1 succeeded, 0 failed, 1 skipped"
    assert "#9: already executed on 2026-12-06 09:00 UTC" in _texts(app.caption)


def test_execute_needs_a_name_and_runs_only_the_selected_rows() -> None:
    approved = [{**APPROVED, "id": number} for number in (4, 5, 6)]
    api = FakeApi(findings=approved)
    app = _open("Scripts", api)
    assert app.button(key="execute").disabled
    app = _as(app, "ann")
    app.session_state["approved_table"] = {"selection": {"rows": [0, 2], "columns": [], "cells": []}}
    app.run()
    assert app.button(key="execute").label == "Dry run"
    app.button(key="execute").click().run()
    assert ("execute", [4, 6], True, None, "ann") in api.calls


def test_execution_presenters() -> None:
    rows = presenters.execution_rows(EXECUTION)
    assert rows[0] == {
        "#": 8, "Outcome": "Succeeded", "Step": "Delete the snapshot",
        "Command": "aws ec2 delete-snapshot --snapshot-id snap-1", "Exit code": 0, "Output": "ok",
    }  # fmt: skip
    assert rows[1]["Step"] == "already executed on 2026-12-06 09:00 UTC"
    assert presenters.execution_problems(EXECUTION) == ["#9: already executed on 2026-12-06 09:00 UTC"]
    assert presenters.number(14.0, True) == "14" and presenters.number(0.1, False) == "0.1"
