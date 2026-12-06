"""Findings page: filter, page and select findings; review one in detail or act on several at once."""

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal

import streamlit as st
import structlog

from dashboard import presenters
from dashboard.api_client import ApiError
from dashboard.config import BadgeColorSettings
from dashboard.context import PageContext
from dashboard.presenters import ANY, FindingLabels

logger = structlog.get_logger(__name__)

FLASH_KEY = "findings_flash"  # message shown after the rerun that follows an action
PAGE_KEY = "findings_page"  # zero-based page index
TABLE_VERSION_KEY = "findings_table_version"  # bumped to clear the row selection
PRIMARY_ACTION = "approve"  # the action shown as the primary button
FILTER_DEFAULTS: dict[str, str | float] = {
    "filter_provider": ANY,
    "filter_rule": ANY,
    "filter_status": ANY,
    "filter_confidence": ANY,
    "filter_min_savings": 0.0,
}

type Item = Mapping[str, Any]  # reason: one finding as returned by the API


def request_filters(**choices: str) -> None:
    """Preset the filters (`provider`, `rule`, `status`, `confidence`) before navigating to this page."""
    _clear_filters()
    for name, value in choices.items():
        st.session_state[f"filter_{name}"] = value


def table_key() -> str:
    """Widget key of the findings table (changes whenever the selection must be cleared)."""
    return f"findings_table_{st.session_state.get(TABLE_VERSION_KEY, 0)}"


def _clear_selection() -> None:
    st.session_state[TABLE_VERSION_KEY] = st.session_state.get(TABLE_VERSION_KEY, 0) + 1


def _first_page() -> None:
    st.session_state[PAGE_KEY] = 0
    _clear_selection()


def _move(step: int) -> None:
    st.session_state[PAGE_KEY] = max(0, st.session_state.get(PAGE_KEY, 0) + step)
    _clear_selection()


def _clear_filters() -> None:
    for key, value in FILTER_DEFAULTS.items():
        st.session_state[key] = value
    _first_page()


def _labels(ctx: PageContext) -> FindingLabels:
    labels = ctx.settings.labels
    return FindingLabels(labels.rules, labels.providers, labels.resource_types, ctx.settings.resource_id_display_len)


def _option_label(names: Mapping[str, str]) -> Callable[[str], str]:
    return lambda value: value if value == ANY else presenters.label(value, names)


def _filters(names: FindingLabels) -> dict[str, str | float]:
    provider, rule, status, confidence, savings = st.columns(5)
    plain = _option_label({})
    choices = {
        "provider": provider.selectbox(
            "Provider", (ANY, *presenters.PROVIDERS), format_func=_option_label(names.providers),
            key="filter_provider", on_change=_first_page,
        ),
        "rule_id": rule.selectbox(
            "Rule", (ANY, *names.rules), format_func=_option_label(names.rules), key="filter_rule",
            on_change=_first_page,
        ),
        "status": status.selectbox(
            "Status", (ANY, *presenters.STATUSES), format_func=plain, key="filter_status", on_change=_first_page
        ),
        "confidence": confidence.selectbox(
            "Confidence", (ANY, *presenters.CONFIDENCES), format_func=plain, key="filter_confidence",
            on_change=_first_page,
        ),
    }  # fmt: skip
    min_savings = savings.number_input(
        "Min savings / month", min_value=0.0, step=1.0, key="filter_min_savings", on_change=_first_page
    )
    return presenters.finding_filters(choices, float(min_savings))


def _chips(filters: Mapping[str, str | float], names: FindingLabels) -> None:
    chips = presenters.filter_chips(filters, names)
    if not chips:
        return
    badges, clear = st.columns([5, 1])
    badges.markdown("Filtered by " + " ".join(f":gray-badge[{chip}]" for chip in chips))
    clear.button("Clear filters", on_click=_clear_filters, key="clear_filters")


def _load(ctx: PageContext, filters: Mapping[str, str | float]) -> tuple[list[Item], int, int]:
    """The current page's findings, the total and the offset; steps back when the page emptied."""
    size = ctx.settings.page_size
    page = st.session_state.get(PAGE_KEY, 0)
    result = ctx.api.list_findings(filters, size, page * size)
    last = presenters.page_count(result["total"], size) - 1
    if page > last:  # e.g. the last open finding of the last page was just approved
        st.session_state[PAGE_KEY] = page = last
        result = ctx.api.list_findings(filters, size, page * size)
    return list(result["items"]), int(result["total"]), page * size


def _badge_column(title: str, values: Sequence[str], colors: Mapping[str, str]) -> Any:  # reason: Streamlit config
    palette = [colors.get(value, "gray") for value in values]
    return st.column_config.MultiselectColumn(
        title, options=list(values), color=palette, format_func=presenters.humanize
    )


def _table(items: Sequence[Item], names: FindingLabels, colors: BadgeColorSettings) -> list[Item]:
    """The findings table; returns the selected findings."""
    config = {
        "Status": _badge_column("Status", presenters.STATUSES, colors.status),
        "Confidence": _badge_column("Confidence", presenters.CONFIDENCES, colors.confidence),
        "#": st.column_config.NumberColumn("#", width="small"),
    }
    event = st.dataframe(
        presenters.finding_rows(items, names),
        hide_index=True,
        column_config=config,
        on_select="rerun",
        selection_mode="multi-row",
        key=table_key(),
    )
    return [items[index] for index in event["selection"]["rows"] if index < len(items)]


def _pager(total: int, offset: int, shown: int) -> None:
    info, previous, following = st.columns([6, 1, 1])
    info.caption(presenters.page_range(total, offset, shown))
    previous.button("Previous", disabled=offset == 0, on_click=_move, args=(-1,), key="page_previous")
    following.button("Next", disabled=offset + shown >= total, on_click=_move, args=(1,), key="page_next")


def _reviewer(ctx: PageContext) -> bool:
    """Whether a reviewer name is set (it goes into the audit trail); explains how to set it if not."""
    if ctx.actor:
        st.caption(f"Recorded in the audit trail as {ctx.actor}.")
        return True
    st.warning("Enter your name under **Acting as** in the sidebar first. It is recorded in the audit trail.")
    return False


def _choose_action(allowed: Sequence[str], scope: str, is_enabled: bool) -> str | None:
    """One button per allowed action (approve is primary); returns the clicked action."""
    clicked = None
    suffix = " selected" if scope == "bulk" else ""
    for column, action in zip(st.columns(len(presenters.ACTIONS)), allowed, strict=False):
        kind: Literal["primary", "secondary"] = "primary" if action == PRIMARY_ACTION else "secondary"
        if column.button(f"{action.capitalize()}{suffix}", key=f"{scope}_{action}", type=kind, disabled=not is_enabled):
            clicked = action
    return clicked


def _done(message: str) -> None:
    st.session_state[FLASH_KEY] = message
    _clear_selection()
    st.rerun()


def _single_actions(ctx: PageContext, finding: Item) -> None:
    allowed = finding.get("allowed_actions", [])
    if not allowed:
        st.caption("No review action is available from this status.")
        return
    is_enabled = _reviewer(ctx)
    note = st.text_input("Note (optional)", max_chars=1000, key="action_note")
    action = _choose_action(allowed, "action", is_enabled)
    if action is not None:
        result = ctx.api.act(finding["id"], action, ctx.actor, note or None)
        _done(f"Finding #{finding['id']} is now {result['finding']['status']}.")


def _remediation(ctx: PageContext, finding_id: int) -> None:
    try:
        plan = ctx.api.remediation_plan(finding_id)
    except ApiError as exc:  # recover: a finding without generated steps is still reviewable
        st.info(f"No remediation steps: {exc.message}")
        return
    for step in plan["steps"]:
        st.markdown(f"**{step['title']}** {presenters.step_marks(step)}")
        st.code(step["cli"], language="bash")
        st.code(step["sdk"], language="python")


def _detail(ctx: PageContext, item: Item, names: FindingLabels) -> None:
    detail = ctx.api.get_finding(item["id"])
    finding = detail["finding"]
    with st.container(border=True):
        st.subheader(presenters.finding_title(finding, names))
        st.caption(finding["resource_id"])
        savings, status, confidence = st.columns(3)
        savings.metric("Savings / month", presenters.money(finding["est_monthly_savings"], finding.get("currency")))
        status.metric("Status", presenters.humanize(finding["status"]))
        confidence.metric("Confidence", presenters.humanize(finding["confidence"]))
        for line in finding["evidence"]:
            st.markdown(f"- {line}")
        _single_actions(ctx, finding)
    with st.expander("Remediation steps (run them from the Scripts page once approved)"):
        _remediation(ctx, finding["id"])
    with st.expander("Audit trail"):
        st.dataframe(presenters.audit_rows(detail["audit"]), hide_index=True)


def _apply_bulk(ctx: PageContext, selected: Sequence[Item], action: str, note: str) -> None:
    targets = [item for item in selected if action in item.get("allowed_actions", [])]
    failed = 0
    for item in targets:
        try:
            ctx.api.act(item["id"], action, ctx.actor, note or None)
        except ApiError as exc:  # recover: one failure must not stop the others; counted in the summary
            logger.warning("bulk_action_failed", finding_id=item["id"], action=action, status=exc.status)
            failed += 1
    _done(presenters.bulk_summary(action, len(targets) - failed, len(selected) - len(targets), failed))


def _bulk(ctx: PageContext, selected: Sequence[Item]) -> None:
    with st.container(border=True):
        st.markdown(f"**{len(selected)} findings selected**")
        is_enabled = _reviewer(ctx)
        note = st.text_input("Note for all selected (optional)", max_chars=1000, key="bulk_note")
        action = _choose_action(presenters.bulk_actions(selected), "bulk", is_enabled)
    if action is not None:
        _apply_bulk(ctx, selected, action, note)


def render(ctx: PageContext) -> None:
    """Render filters, the findings table and the selected finding(s).

    Raises:
        ApiError: when an API call fails (shown by the app's error boundary).
    """
    if flash := st.session_state.pop(FLASH_KEY, None):
        st.success(flash)
    names = _labels(ctx)
    filters = _filters(names)
    _chips(filters, names)
    items, total, offset = _load(ctx, filters)
    if not items:
        st.info("No findings match these filters.")
        return
    selected = _table(items, names, ctx.settings.badge_colors)
    _pager(total, offset, len(items))
    if not selected:
        st.caption("Select a row to review a finding, or several rows to approve or ignore them together.")
    elif len(selected) > 1:
        _bulk(ctx, selected)
    else:
        _detail(ctx, selected[0], names)
