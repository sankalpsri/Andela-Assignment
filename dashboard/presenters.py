"""Pure formatting of API responses for display. No Streamlit, no I/O: unit-tested directly."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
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
EXECUTION_OUTCOMES = ("succeeded", "failed", "skipped", "dry_run")  # the API's ExecutionOutcome values
PROBLEM_OUTCOMES = frozenset({"failed", "skipped"})  # outcomes explained under the results table
ANY = "(any)"  # filter choice meaning "no filter"
ACTION_PAST = {"approve": "Approved", "ignore": "Ignored", "reopen": "Reopened"}  # one per API action
ELLIPSIS = "…"
SCRIPT_FORMAT_LABELS = {"sh": "Bash script (.sh)", "py": "Python script (.py)"}  # one per script format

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


def humanize(value: str) -> str:
    """`idle_vm` → `Idle vm` (fallback when no display name is configured)."""
    return value.replace("_", " ").strip().capitalize()


def label(value: str | None, names: Mapping[str, str]) -> str:
    """Configured display name, else the humanized value; missing → `(none)`."""
    if not value:
        return "(none)"
    return names.get(value) or humanize(value)


def _parse(value: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _day(moment: datetime) -> str:
    return f"{moment.day} {moment:%b %Y}"  # portable "3 Aug 2026" (no platform-specific `%-d`)


def display_date(value: object) -> str:
    """ISO date or timestamp → `3 Aug 2026`; unreadable values are shown as given (`?` when empty)."""
    moment = _parse(value)
    return _day(moment) if moment else str(value or "?")


def display_time(value: object) -> str:
    """ISO timestamp → `6 Dec 2026, 09:30 UTC`."""
    moment = _parse(value)
    return f"{_day(moment)}, {moment:%H:%M} UTC" if moment else str(value or "?")


def period_caption(block: Mapping[str, Any]) -> str:
    """`Billing period 1 Oct 2026 – 30 Nov 2026`."""
    return f"Billing period {display_date(block.get('period_start'))} – {display_date(block.get('period_end'))}"


def breakdown_chart(
    block: Mapping[str, Any], dimension: str, names: Mapping[str, str] | None = None
) -> dict[str, list[Any]]:
    """Column data (`key`, `Monthly savings`, `findings`) for one breakdown, largest first.

    Keys are shown with their display names when `names` is given (rules, providers), else as is (regions).
    """
    groups = sorted(
        block.get("breakdowns", {}).get(dimension, []),
        key=lambda group: to_decimal(group["monthly_savings"]),
        reverse=True,
    )
    return {
        dimension: [label(group["key"], names) if names is not None else group["key"] or "(none)" for group in groups],
        "Monthly savings": [float(to_decimal(group["monthly_savings"])) for group in groups],
        "findings": [group["findings"] for group in groups],
        "key": [group["key"] for group in groups],
    }


def short_resource(resource_id: str, max_len: int) -> str:
    """Last path segment of long IDs (ARNs, Azure IDs), capped at `max_len` with an ellipsis."""
    if len(resource_id) <= max_len:
        return resource_id
    tail = ELLIPSIS + resource_id.rsplit("/", 1)[-1]
    return tail if len(tail) <= max_len else ELLIPSIS + resource_id[-(max_len - 1) :]


@dataclass(frozen=True, slots=True)
class FindingLabels:
    """Display names used by the findings table and titles."""

    rules: Mapping[str, str]
    providers: Mapping[str, str]
    resource_types: Mapping[str, str]
    resource_id_len: int


def finding_rows(items: Sequence[Mapping[str, Any]], names: FindingLabels) -> list[Row]:
    """Table rows, decision columns first. Status and confidence are one-item lists (shown as badges)."""
    return [
        {
            "Savings / month": money(item["est_monthly_savings"], item.get("currency")),
            "Status": [item["status"]],
            "Confidence": [item["confidence"]],
            "Rule": label(item["rule_id"], names.rules),
            "Resource": short_resource(item["resource_id"], names.resource_id_len),
            "Region": item.get("region") or "",
            "Provider": label(item["provider"], names.providers),
            "#": item["id"],
        }
        for item in items
    ]


def finding_title(item: Mapping[str, Any], names: FindingLabels) -> str:
    """`#7 Idle VM · i-0abc` (short resource)."""
    resource = short_resource(item["resource_id"], names.resource_id_len)
    return f"#{item['id']} {label(item['rule_id'], names.rules)} · {resource}"


def audit_rows(events: Sequence[Mapping[str, Any]]) -> list[Row]:
    """Audit trail rows, as returned (oldest first)."""
    return [
        {
            "When": display_time(event["at"]),
            "Who": event["actor"],
            "Action": humanize(event["action"]),
            "Change": f"{humanize(event['from_status'])} → {humanize(event['to_status'])}",
            "Note": event.get("note") or "",
        }
        for event in events
    ]


def page_count(total: int, page_size: int) -> int:
    """Number of pages for `total` items (at least 1)."""
    return max(1, -(-total // page_size))


def page_range(total: int, offset: int, shown: int) -> str:
    """`1–25 of 40 findings` (`0 findings` when empty)."""
    if not total or not shown:
        return f"{total} findings"
    return f"{offset + 1}–{offset + shown} of {total} findings"


def filter_chips(filters: Mapping[str, str | float], names: FindingLabels) -> list[str]:
    """`Provider: AWS`, `Rule: Idle VM`, … for the active filters, in widget order."""
    display: dict[str, tuple[str, Mapping[str, str]]] = {
        "provider": ("Provider", names.providers),
        "rule_id": ("Rule", names.rules),
        "status": ("Status", {}),
        "confidence": ("Confidence", {}),
    }
    chips = [f"{title}: {label(str(filters[key]), table)}" for key, (title, table) in display.items() if key in filters]
    return [*chips, f"Min savings: {filters['min_savings']:g}/month"] if "min_savings" in filters else chips


def bulk_actions(items: Sequence[Mapping[str, Any]]) -> list[str]:
    """Actions allowed for at least one of the items, in the API's action order."""
    allowed = {action for item in items for action in item.get("allowed_actions", [])}
    return [action for action in ACTIONS if action in allowed]


def bulk_summary(action: str, done: int, skipped: int, failed: int) -> str:
    """One line such as `Approved 3 findings. Skipped 1 (not allowed from its status).`."""
    parts = [f"{ACTION_PAST[action]} {done} finding{'s' * (done != 1)}."]
    if skipped:
        parts.append(f"Skipped {skipped} (not allowed from {'their' if skipped > 1 else 'its'} status).")
    if failed:
        parts.append(f"{failed} failed.")
    return " ".join(parts)


def step_marks(step: Mapping[str, Any]) -> str:
    """Markdown badges for a remediation step: destructive (red), commented out (gray)."""
    marks = [":red-badge[Destructive]"] * bool(step["is_destructive"])
    marks += [":gray-badge[Commented out in scripts]"] * bool(step["is_commented"])
    return " ".join(marks)


def finding_filters(choices: Mapping[str, str], min_savings: float) -> dict[str, str | float]:
    """Query filters from the filter widgets; `(any)` and empty values are left out."""
    filters: dict[str, str | float] = {
        name: value.strip() for name, value in choices.items() if value.strip() and value != ANY
    }
    return {**filters, "min_savings": min_savings} if min_savings > 0 else filters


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


def nav_title(title: str, count: int | None) -> str:
    """Menu label with a count when there is one: `Findings (12)`."""
    return f"{title} ({count})" if count else title


def _period_days(block: Mapping[str, Any]) -> int:
    start, end = _parse(block.get("period_start")), _parse(block.get("period_end"))
    return (end - start).days + 1 if start and end and end >= start else 0


def savings_headline(block: Mapping[str, Any], days_per_month: int) -> tuple[str, str]:
    """Headline and its context line.

    `You could save 209.44 USD/month` and `14% of average monthly spend (2,279.31 USD over 120 days)`.
    """
    currency = block["currency"]
    potential, spend = to_decimal(block["potential_monthly_savings"]), to_decimal(block["total_spend"])
    headline = f"You could save {money(potential, currency)}/month"
    days = _period_days(block)
    if not days or not spend:
        return headline, f"Total spend {money(spend, currency)}"
    monthly_spend = spend / days * days_per_month
    share = potential / monthly_spend * 100
    return headline, f"{share:.0f}% of average monthly spend ({money(spend, currency)} over {days} days)"


def approved_progress(block: Mapping[str, Any]) -> tuple[float, str]:
    """Share of the potential savings already approved (0–1) and its label."""
    currency = block["currency"]
    approved, potential = to_decimal(block["approved_monthly_savings"]), to_decimal(block["potential_monthly_savings"])
    ratio = float(min(approved / potential, Decimal(1))) if potential else 0.0
    return ratio, f"Approved so far: {money(approved, currency)} of {money(potential, currency)} per month"


@dataclass(frozen=True, slots=True)
class NextStep:
    """What the user should do next, and the page that does it."""

    message: str
    button: str
    page: str
    status_filter: str | None


def next_step(counts: Mapping[str, int]) -> NextStep | None:
    """Review open findings first, then export approved ones; nothing when both are done."""
    open_count, approved = counts.get("open", 0), counts.get("approved", 0)
    if open_count:
        noun = "finding is" if open_count == 1 else "findings are"
        return NextStep(f"{open_count} {noun} waiting for review.", "Review now", "findings", "open")
    if approved:
        noun = "finding is" if approved == 1 else "findings are"
        return NextStep(f"{approved} approved {noun} ready to export.", "Get the script", "scripts", None)
    return None


@dataclass(frozen=True, slots=True)
class FileResult:
    """The outcome of importing one file: the API's report, or its error message."""

    name: str
    report: Mapping[str, Any] | None
    error: str | None


def import_rows(results: Sequence[FileResult], providers: Mapping[str, str], formats: Mapping[str, str]) -> list[Row]:
    """One row per imported file: what it was recognised as and how many rows were kept."""
    rows: list[Row] = []
    for result in results:
        report = result.report or {}
        upload = report.get("upload", {})
        recognised = (
            f"{label(report['source_format'], formats)} · {humanize(upload['kind'])} · "
            f"{label(upload.get('provider'), providers)}"
            if report
            else ""
        )
        rows.append({
            "File": result.name,
            "Result": "Imported" if report else "Failed",
            "Recognised as": recognised,
            "Accepted": report.get("accepted_rows", 0),
            "Skipped": report.get("skipped_rows", 0),
            "Rejected": report.get("rejected_rows", 0),
            "Problem": result.error or "",
        })  # fmt: skip
    return rows


def import_summary(results: Sequence[FileResult]) -> str:
    """One line such as `2 files imported, 1 failed.`."""
    imported = sum(1 for result in results if result.report)
    failed = len(results) - imported
    text = f"{imported} file{'s' * (imported != 1)} imported"
    return f"{text}, {failed} failed." if failed else f"{text}."


def upload_history_rows(items: Sequence[Mapping[str, Any]], providers: Mapping[str, str]) -> list[Row]:
    """Recent uploads, newest first."""
    return [
        {
            "Uploaded": display_time(item["uploaded_at"]),
            "File": item["filename"],
            "Kind": humanize(item["kind"]),
            "Provider": label(item.get("provider"), providers),
            "Rows": item["row_count"],
            "Rejected": item["rejected_rows"],
        }
        for item in items
    ]


def approved_overview(summary: Mapping[str, Any]) -> str | None:
    """`3 approved findings · 37.10 USD/month` (one amount per currency); None when nothing is approved."""
    count = summary.get("findings_by_status", {}).get("approved", 0)
    if not count:
        return None
    amounts = [
        f"{money(block['approved_monthly_savings'], block['currency'])}/month"
        for block in summary.get("currencies", [])
    ]
    noun = "finding" if count == 1 else "findings"
    return " · ".join([f"{count} approved {noun}", *amounts])


def export_rows(items: Sequence[Mapping[str, Any]], names: FindingLabels) -> list[Row]:
    """Approved findings that go into the script."""
    return [
        {
            "Finding": finding_title(item, names),
            "Savings / month": money(item["est_monthly_savings"], item.get("currency")),
            "Region": item.get("region") or "",
        }
        for item in items
    ]


def number(value: float, is_integer: bool) -> str:
    """`14` for integer parameters, `0.1` / `5` for decimals (no trailing zeros)."""
    return f"{int(value):,}" if is_integer else f"{value:,.6g}"


def rule_badge(item: Mapping[str, Any]) -> str:
    """Status badge of a rule card."""
    return ":green-badge[Enabled]" if item["is_enabled"] else ":gray-badge[Disabled]"


def rule_caption(item: Mapping[str, Any]) -> str:
    """Who customized the rule, or that it uses the configured defaults."""
    if item["updated_by"] is None:
        return "Configured defaults"
    return f"Customized by {item['updated_by']} on {display_time(item['updated_at'])}"


def execution_summary(report: Mapping[str, Any]) -> str:
    """`Dry run: 3 findings, 5 commands listed` or `2 succeeded, 1 failed, 0 skipped`."""
    runs = report["runs"]
    if report["is_dry_run"]:
        commands = sum(len(run["steps"]) for run in runs if run["outcome"] == "dry_run")
        skipped = sum(1 for run in runs if run["outcome"] == "skipped")
        return f"Dry run: {len(runs) - skipped} findings, {commands} commands listed, {skipped} skipped. Nothing ran."
    counts = {outcome: sum(1 for run in runs if run["outcome"] == outcome) for outcome in EXECUTION_OUTCOMES}
    return f"{counts['succeeded']} succeeded, {counts['failed']} failed, {counts['skipped']} skipped"


def execution_rows(report: Mapping[str, Any]) -> list[Row]:
    """One row per command (or per finding when nothing ran)."""
    rows: list[Row] = []
    for run in report["runs"]:
        base = {"#": run["finding_id"], "Outcome": humanize(run["outcome"])}
        if not run["steps"]:
            rows.append({**base, "Step": run["message"], "Command": "", "Exit code": None, "Output": ""})
        rows.extend(
            {**base, "Step": step["title"], "Command": step["command"], "Exit code": step["exit_code"],
             "Output": step["output"].strip()}
            for step in run["steps"]
        )  # fmt: skip
    return rows


def execution_problems(report: Mapping[str, Any]) -> list[str]:
    """`#12: stopped at 'Delete the volume' (exit code 255) …` for each finding that did not run cleanly."""
    return [f"#{run['finding_id']}: {run['message']}" for run in report["runs"] if run["outcome"] in PROBLEM_OUTCOMES]
