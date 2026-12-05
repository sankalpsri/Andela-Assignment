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
    assert presenters.period_caption(block) == "Billing period 2026-10-01 → 2026-11-30"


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
    assert chart == {"region": ["(none)", "eu"], "monthly_savings": [50.25, 5.0], "findings": [3, 1]}
    assert presenters.breakdown_chart({}, "rule") == {"rule": [], "monthly_savings": [], "findings": []}


def test_finding_rows_and_label() -> None:
    (row,) = presenters.finding_rows([FINDING])
    assert row["savings / month"] == "70.50 USD"
    assert row["resource"] == "i-0abc"
    assert presenters.finding_label(FINDING) == "#7 idle_vm · i-0abc (open)"


def test_audit_rows_show_the_transition() -> None:
    event = {"at": "t", "actor": "ann", "action": "approve", "from_status": "open", "to_status": "approved"}
    assert presenters.audit_rows([event])[0]["change"] == "open → approved"


@pytest.mark.parametrize(("total", "expected"), [(0, 1), (25, 1), (26, 2), (50, 2)])
def test_page_count(total: int, expected: int) -> None:
    assert presenters.page_count(total, 25) == expected


def test_finding_filters_drop_any_and_blank_values() -> None:
    choices = {"provider": presenters.ANY, "rule_id": "  idle_vm ", "status": "open", "confidence": ""}
    assert presenters.finding_filters(choices, 0.0) == {"rule_id": "idle_vm", "status": "open"}
    assert presenters.finding_filters({}, 2.5) == {"min_savings": 2.5}


def test_upload_and_analysis_summaries() -> None:
    report = {
        "upload": {"filename": "aws.csv", "kind": "billing"},
        "source_format": "aws_cur_legacy",
        "accepted_rows": 10,
        "skipped_rows": 2,
        "rejected_rows": 1,
    }
    assert presenters.upload_summary(report) == (
        "aws.csv: aws_cur_legacy (billing) — 10 accepted, 2 skipped, 1 rejected"
    )
    assert presenters.analysis_summary(ANALYSIS) == "Analysed 40 resources up to 2026-11-30: 13 findings"
    assert presenters.analysis_rows(ANALYSIS) == [{"rule": "idle_vm", "high": 2, "suspected": 1}]
