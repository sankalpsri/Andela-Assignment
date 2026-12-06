"""Pure formatting of API responses for display. No Streamlit, no I/O: unit-tested directly."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

# Values of the API's enums (the API contract; tests check them against its OpenAPI schema).
PROVIDERS = ("aws", "azure")
UPLOAD_KINDS = ("billing", "inventory", "metrics")
STATUSES = ("open", "approved", "ignored")
CONFIDENCES = ("high", "suspected")
ACTIONS = ("approve", "ignore", "reopen")
SCRIPT_FORMATS = ("sh", "py")
SYNC_STATUSES = ("ingested", "unchanged", "failed")
BREAKDOWN_DIMENSIONS = ("rule", "provider", "region")
ANY = "(any)"  # filter choice meaning "no filter"

type Row = dict[str, Any]  # reason: one table row of mixed display values


@dataclass(frozen=True, slots=True)
class Kpi:
    """One metric tile."""

    label: str
    value: str


def to_decimal(value: object) -> Decimal:
    """API money (a JSON string or number) as a Decimal; anything unreadable is zero."""
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal(0)


def money(value: object, currency: str | None) -> str:
    """`1,234.56 USD`; no currency → just the amount."""
    amount = f"{to_decimal(value).quantize(Decimal('0.01')):,}"
    return f"{amount} {currency}" if currency else amount


def status_kpis(summary: Mapping[str, Any]) -> list[Kpi]:
    """Finding counts per status, in the API's status order."""
    counts: Mapping[str, int] = summary.get("findings_by_status", {})
    return [Kpi(status.capitalize(), str(counts.get(status, 0))) for status in STATUSES]


def currency_kpis(block: Mapping[str, Any]) -> list[Kpi]:
    """Spend and savings tiles for one currency."""
    currency = block["currency"]
    return [
        Kpi("Total spend", money(block["total_spend"], currency)),
        Kpi("Potential savings / month", money(block["potential_monthly_savings"], currency)),
        Kpi("Approved savings / month", money(block["approved_monthly_savings"], currency)),
    ]


def period_caption(block: Mapping[str, Any]) -> str:
    """`Billing period 2026-10-01 → 2026-11-30`."""
    return f"Billing period {block.get('period_start') or '?'} → {block.get('period_end') or '?'}"


def breakdown_chart(block: Mapping[str, Any], dimension: str) -> dict[str, list[Any]]:
    """Column data (`key`, `monthly_savings`, `findings`) for one breakdown, largest first."""
    groups = sorted(
        block.get("breakdowns", {}).get(dimension, []),
        key=lambda group: to_decimal(group["monthly_savings"]),
        reverse=True,
    )
    return {
        dimension: [group["key"] or "(none)" for group in groups],
        "monthly_savings": [float(to_decimal(group["monthly_savings"])) for group in groups],
        "findings": [group["findings"] for group in groups],
    }


def finding_rows(items: Sequence[Mapping[str, Any]]) -> list[Row]:
    """Table rows for a page of findings."""
    return [
        {
            "id": item["id"],
            "rule": item["rule_id"],
            "provider": item["provider"],
            "type": item["resource_type"],
            "resource": item["resource_id"],
            "region": item.get("region") or "",
            "savings / month": money(item["est_monthly_savings"], item.get("currency")),
            "confidence": item["confidence"],
            "status": item["status"],
        }
        for item in items
    ]


def finding_label(item: Mapping[str, Any]) -> str:
    """Short label for picking a finding: `#7 idle_vm · i-0abc (open)`."""
    return f"#{item['id']} {item['rule_id']} · {item['resource_id']} ({item['status']})"


def audit_rows(events: Sequence[Mapping[str, Any]]) -> list[Row]:
    """Audit trail rows, as returned (oldest first)."""
    return [
        {
            "at": event["at"],
            "actor": event["actor"],
            "action": event["action"],
            "change": f"{event['from_status']} → {event['to_status']}",
            "note": event.get("note") or "",
        }
        for event in events
    ]


def page_count(total: int, page_size: int) -> int:
    """Number of pages for `total` items (at least 1)."""
    return max(1, -(-total // page_size))


def finding_filters(choices: Mapping[str, str], min_savings: float) -> dict[str, str | float]:
    """Query filters from the filter widgets; `(any)` and empty values are left out."""
    filters: dict[str, str | float] = {
        name: value.strip() for name, value in choices.items() if value.strip() and value != ANY
    }
    return {**filters, "min_savings": min_savings} if min_savings > 0 else filters


def upload_summary(report: Mapping[str, Any]) -> str:
    """One line describing an upload report."""
    upload = report["upload"]
    return (
        f"{upload['filename']}: {report['source_format']} ({upload['kind']}) — "
        f"{report['accepted_rows']} accepted, {report['skipped_rows']} skipped, {report['rejected_rows']} rejected"
    )


def analysis_summary(report: Mapping[str, Any]) -> str:
    """One line describing an analysis run."""
    return (
        f"Analysed {report['resources_analyzed']} resources up to {report['reference_date']}: "
        f"{report['findings_total']} findings"
    )


def analysis_rows(report: Mapping[str, Any]) -> list[Row]:
    """Findings per rule and confidence."""
    by_rule: Mapping[str, Mapping[str, int]] = report.get("findings_by_rule", {})
    return [{"rule": rule, **counts} for rule, counts in sorted(by_rule.items())]


def source_labels(sources: Sequence[Mapping[str, Any]]) -> str:
    """`aws_s3_cur (aws), azure_cost_details (azure)`."""
    return ", ".join(f"{source['name']} ({source['provider']})" for source in sources)


def sync_rows(report: Mapping[str, Any]) -> list[Row]:
    """One row per fetched file, across sources."""
    return [
        {
            "source": source["source"],
            "file": file["name"],
            "status": file["status"],
            "rows": file["accepted_rows"],
            "error": file.get("error") or "",
        }
        for source in report["sources"]
        for file in source["files"]
    ]


def sync_summary(report: Mapping[str, Any]) -> str:
    """`3 files (2 ingested, 1 unchanged, 0 failed) for 2026-11-01 → 2026-12-06`."""
    statuses = [row["status"] for row in sync_rows(report)]
    counts = ", ".join(f"{statuses.count(status)} {status}" for status in SYNC_STATUSES)
    window = report["window"]
    return f"{len(statuses)} files ({counts}) for {window['start']} → {window['end']}"


def sync_errors(report: Mapping[str, Any]) -> list[str]:
    """`<source>: <error>` for each source that failed."""
    return [f"{source['source']}: {source['error']}" for source in report["sources"] if source.get("error")]
