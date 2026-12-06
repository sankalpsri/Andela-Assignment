"""Pure presentation helpers."""

from decimal import Decimal

import pytest

from dashboard import presenters
from tests.dashboard.fakes import ANALYSIS, FINDING, SUMMARY


@pytest.mark.parametrize(
    ("value", "currency", "expected"),
    [("1234.5", "USD", "1,234.50 USD"), (3, None, "3.00"), ("not-money", "EUR", "0.00 EUR")],
)
def test_money(value: object, currency: str | None, expected: str) -> None:
    assert presenters.money(value, currency) == expected


def test_to_decimal_keeps_precision() -> None:
    assert presenters.to_decimal("0.1") + presenters.to_decimal("0.2") == Decimal("0.3")


def test_status_kpis_follow_status_order_and_default_to_zero() -> None:
    kpis = presenters.status_kpis({"findings_by_status": {"approved": 2}})
    assert [(kpi.label, kpi.value) for kpi in kpis] == [("Open", "0"), ("Approved", "2"), ("Ignored", "0")]


def test_currency_kpis_and_period() -> None:
    block = SUMMARY["currencies"][0]
    assert [kpi.value for kpi in presenters.currency_kpis(block)] == ["1,234.50 USD", "300.00 USD", "70.50 USD"]
    assert presenters.period_caption(block) == "Billing period 1 Oct 2026 – 30 Nov 2026"
    assert presenters.period_caption({}) == "Billing period ? – ?"


def test_breakdown_chart_sorts_by_savings_and_names_missing_keys() -> None:
    block = {
        "breakdowns": {
            "region": [
                {"key": "eu", "findings": 1, "monthly_savings": "5"},
                {"key": None, "findings": 3, "monthly_savings": "50.25"},
            ]
        }
    }
    chart = presenters.breakdown_chart(block, "region")
    assert chart == {
        "region": ["(none)", "eu"], "Monthly savings": [50.25, 5.0], "findings": [3, 1], "key": [None, "eu"]
    }  # fmt: skip
    assert presenters.breakdown_chart({}, "rule") == {"rule": [], "Monthly savings": [], "findings": [], "key": []}
    rules = {"breakdowns": {"rule": [{"key": "idle_vm", "findings": 1, "monthly_savings": "1"},
                                     {"key": "new_rule", "findings": 1, "monthly_savings": "0.5"}]}}  # fmt: skip
    assert presenters.breakdown_chart(rules, "rule", {"idle_vm": "Idle VM"})["rule"] == ["Idle VM", "New rule"]


NAMES = presenters.FindingLabels({"idle_vm": "Idle VM"}, {"aws": "AWS"}, {}, resource_id_len=16)
AZURE_ID = "/subscriptions/0000/resourceGroups/rg-legacy/providers/Microsoft.Compute/disks/disk-orphan-1"


def test_finding_rows_put_decision_columns_first() -> None:
    (row,) = presenters.finding_rows([FINDING], NAMES)
    assert list(row)[:3] == ["Savings / month", "Status", "Confidence"]
    assert (row["Savings / month"], row["Status"], row["Confidence"]) == ("70.50 USD", ["open"], ["high"])
    assert (row["Rule"], row["Provider"], row["Resource"], row["#"]) == ("Idle VM", "AWS", "i-0abc", 7)
    assert presenters.finding_title(FINDING, NAMES) == "#7 Idle VM · i-0abc"


@pytest.mark.parametrize(
    ("resource_id", "expected"),
    [
        ("i-0abc", "i-0abc"),
        (AZURE_ID, "…disk-orphan-1"),
        ("arn:aws:ec2:us-east-1:123456789012:snapshot/snap-0b05", "…snap-0b05"),
        ("x" * 40, "…" + "x" * 15),
    ],
)
def test_short_resource(resource_id: str, expected: str) -> None:
    assert presenters.short_resource(resource_id, 16) == expected


def test_labels_humanize_unknown_values() -> None:
    assert presenters.label("idle_vm", {"idle_vm": "Idle VM"}) == "Idle VM"
    assert presenters.label("old_snapshot", {}) == "Old snapshot"
    assert presenters.label(None, {}) == "(none)"


def test_dates_are_readable() -> None:
    assert presenters.display_date("2026-08-03T00:00:00Z") == "3 Aug 2026"
    assert presenters.display_time("2026-12-06T09:30:00Z") == "6 Dec 2026, 09:30 UTC"
    assert presenters.display_date("not a date") == "not a date"
    assert presenters.display_time(None) == "?"


def test_audit_rows_show_the_transition() -> None:
    event = {"at": "2026-12-02T08:05:00Z", "actor": "ann", "action": "approve", "from_status": "open",
             "to_status": "approved"}  # fmt: skip
    (row,) = presenters.audit_rows([event])
    assert (row["When"], row["Action"], row["Change"]) == ("2 Dec 2026, 08:05 UTC", "Approve", "Open → Approved")


@pytest.mark.parametrize(("total", "offset", "shown", "expected"),
                         [(30, 0, 25, "1–25 of 30 findings"), (30, 25, 5, "26–30 of 30 findings"),
                          (0, 0, 0, "0 findings")])  # fmt: skip
def test_page_range(total: int, offset: int, shown: int, expected: str) -> None:
    assert presenters.page_range(total, offset, shown) == expected


def test_filter_chips() -> None:
    filters: dict[str, str | float] = {"provider": "aws", "rule_id": "idle_vm", "status": "open", "min_savings": 2.5}
    assert presenters.filter_chips(filters, NAMES) == [
        "Provider: AWS", "Rule: Idle VM", "Status: Open", "Min savings: 2.5/month"
    ]  # fmt: skip
    assert presenters.filter_chips({}, NAMES) == []


def test_bulk_actions_and_summary() -> None:
    items = [{"allowed_actions": ["approve", "ignore"]}, {"allowed_actions": ["reopen"]}, {}]
    assert presenters.bulk_actions(items) == ["approve", "ignore", "reopen"]
    assert presenters.bulk_summary("approve", 3, 0, 0) == "Approved 3 findings."
    assert (
        presenters.bulk_summary("ignore", 1, 2, 1)
        == "Ignored 1 finding. Skipped 2 (not allowed from their status). 1 failed."
    )


def test_step_marks() -> None:
    assert presenters.step_marks({"is_destructive": True, "is_commented": True}) == (
        ":red-badge[Destructive] :gray-badge[Commented out in scripts]"
    )
    assert presenters.step_marks({"is_destructive": False, "is_commented": False}) == ""


@pytest.mark.parametrize(("total", "expected"), [(0, 1), (25, 1), (26, 2), (50, 2)])
def test_page_count(total: int, expected: int) -> None:
    assert presenters.page_count(total, 25) == expected


def test_finding_filters_drop_any_and_blank_values() -> None:
    choices = {"provider": presenters.ANY, "rule_id": "  idle_vm ", "status": "open", "confidence": ""}
    assert presenters.finding_filters(choices, 0.0) == {"rule_id": "idle_vm", "status": "open"}
    assert presenters.finding_filters({}, 2.5) == {"min_savings": 2.5}


def test_analysis_summaries() -> None:
    assert presenters.analysis_summary(ANALYSIS) == "Analysed 40 resources up to 2026-11-30: 13 findings"
    assert presenters.analysis_rows(ANALYSIS) == [{"rule": "idle_vm", "high": 2, "suspected": 1}]


def test_nav_title_shows_a_count_only_when_there_is_one() -> None:
    assert presenters.nav_title("Findings", 12) == "Findings (12)"
    assert presenters.nav_title("Findings", 0) == "Findings"
    assert presenters.nav_title("Overview", None) == "Overview"


def test_savings_headline_relates_savings_to_monthly_spend() -> None:
    block = SUMMARY["currencies"][0]  # 1,234.50 USD over 61 days, 300 USD/month potential
    headline, context = presenters.savings_headline(block, 30)
    assert headline == "You could save 300.00 USD/month"
    assert context == "49% of average monthly spend (1,234.50 USD over 61 days)"
    undated = {**block, "period_start": None}
    assert presenters.savings_headline(undated, 30)[1] == "Total spend 1,234.50 USD"


def test_approved_progress_is_a_capped_share() -> None:
    block = SUMMARY["currencies"][0]
    assert presenters.approved_progress(block) == (0.235, "Approved so far: 70.50 USD of 300.00 USD per month")
    assert presenters.approved_progress({**block, "potential_monthly_savings": "0"})[0] == 0.0
    assert presenters.approved_progress({**block, "approved_monthly_savings": "999"})[0] == 1.0


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ({"open": 1, "approved": 4}, ("1 finding is waiting for review.", "findings", "open")),
        ({"open": 3}, ("3 findings are waiting for review.", "findings", "open")),
        ({"approved": 1}, ("1 approved finding is ready to export.", "scripts", None)),
        ({"approved": 2, "ignored": 1}, ("2 approved findings are ready to export.", "scripts", None)),
    ],
)
def test_next_step_reviews_first_then_exports(counts: dict[str, int], expected: tuple[str, str, str | None]) -> None:
    step = presenters.next_step(counts)
    assert step is not None
    assert (step.message, step.page, step.status_filter) == expected


def test_no_next_step_when_everything_is_reviewed() -> None:
    assert presenters.next_step({"ignored": 2}) is None


def test_import_rows_and_summary() -> None:
    report = {
        "upload": {"kind": "billing", "provider": "aws"},
        "source_format": "aws_cur_legacy",
        "accepted_rows": 10,
        "skipped_rows": 2,
        "rejected_rows": 1,
    }
    results = [presenters.FileResult("a.csv", report, None), presenters.FileResult("b.csv", None, "Duplicate upload")]
    rows = presenters.import_rows(results, {"aws": "AWS"}, {"aws_cur_legacy": "AWS CUR (legacy)"})
    assert rows[0] == {
        "File": "a.csv", "Result": "Imported", "Recognised as": "AWS CUR (legacy) · Billing · AWS",
        "Accepted": 10, "Skipped": 2, "Rejected": 1, "Problem": "",
    }  # fmt: skip
    assert (rows[1]["Result"], rows[1]["Recognised as"], rows[1]["Problem"]) == ("Failed", "", "Duplicate upload")
    assert presenters.import_summary(results) == "1 file imported, 1 failed."
    assert presenters.import_summary(results[:1] * 2) == "2 files imported."


def test_upload_history_rows() -> None:
    item = {"uploaded_at": "2026-12-06T09:30:00Z", "filename": "m.csv", "kind": "metrics", "provider": None,
            "row_count": 5, "rejected_rows": 0}  # fmt: skip
    (row,) = presenters.upload_history_rows([item], {})
    assert (row["File"], row["Kind"], row["Provider"], row["Rows"]) == ("m.csv", "Metrics", "(none)", 5)


def test_approved_overview_and_export_rows() -> None:
    assert presenters.approved_overview(SUMMARY) == "2 approved findings · 70.50 USD/month"
    assert presenters.approved_overview({"findings_by_status": {"approved": 1}}) == "1 approved finding"
    assert presenters.approved_overview({"findings_by_status": {"open": 1}}) is None
    names = presenters.FindingLabels({"idle_vm": "Idle VM"}, {"aws": "AWS"}, {"vm": "VM"}, 12)
    (row,) = presenters.export_rows([FINDING], names)
    assert row["Finding"].startswith("#7 ")
    assert (row["Savings / month"], row["Region"]) == ("70.50 USD", "us-east-1")
