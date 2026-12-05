"""Findings page: filter and page through findings, inspect one, approve, ignore or reopen it."""

from collections.abc import Mapping
from typing import Any

import streamlit as st

from dashboard import presenters
from dashboard.api_client import ApiError
from dashboard.context import PageContext

FLASH_KEY = "findings_flash"  # message shown after the rerun that follows an action


def _filters() -> dict[str, str | float]:
    provider, rule, status, confidence, savings = st.columns(5)
    choices = {
        "provider": provider.selectbox("Provider", (presenters.ANY, *presenters.PROVIDERS)),
        "rule_id": rule.text_input("Rule id"),
        "status": status.selectbox("Status", (presenters.ANY, *presenters.STATUSES)),
        "confidence": confidence.selectbox("Confidence", (presenters.ANY, *presenters.CONFIDENCES)),
    }
    min_savings = savings.number_input("Min savings / month", min_value=0.0, step=1.0)
    return presenters.finding_filters(choices, float(min_savings))


def _remediation(ctx: PageContext, finding_id: int) -> None:
    try:
        plan = ctx.api.remediation_plan(finding_id)
    except ApiError as exc:  # recover: a finding without generated steps is still reviewable
        st.info(f"No remediation steps: {exc.message}")
        return
    for step in plan["steps"]:
        marks = " · destructive" * step["is_destructive"] + " · commented out" * step["is_commented"]
        st.markdown(f"**{step['title']}**{marks}")
        st.code(step["cli"], language="bash")
        st.code(step["sdk"], language="python")


def _actions(ctx: PageContext, finding_id: int) -> None:
    note = st.text_input("Note (optional)", max_chars=1000)
    for column, action in zip(st.columns(len(presenters.ACTIONS)), presenters.ACTIONS, strict=True):
        if column.button(action.capitalize(), key=f"action_{action}"):
            result = ctx.api.act(finding_id, action, ctx.actor, note or None)
            st.session_state[FLASH_KEY] = f"Finding #{finding_id} is now {result['finding']['status']}."
            st.rerun()


def _detail(ctx: PageContext, item: Mapping[str, Any]) -> None:
    detail = ctx.api.get_finding(item["id"])
    finding = detail["finding"]
    st.subheader(presenters.finding_label(finding))
    for line in finding["evidence"]:
        st.markdown(f"- {line}")
    _actions(ctx, finding["id"])
    st.markdown("**Remediation steps** (generated only, never run)")
    _remediation(ctx, finding["id"])
    st.markdown("**Audit trail**")
    st.dataframe(presenters.audit_rows(detail["audit"]), hide_index=True)


def render(ctx: PageContext) -> None:
    """Render the findings table and the selected finding.

    Raises:
        ApiError: when an API call fails (shown by the app's error boundary).
    """
    if flash := st.session_state.pop(FLASH_KEY, None):
        st.success(flash)
    filters = _filters()
    page_size = ctx.settings.page_size
    page = st.number_input("Page", min_value=1, step=1)
    result = ctx.api.list_findings(filters, page_size, (int(page) - 1) * page_size)
    pages = presenters.page_count(result["total"], page_size)
    st.caption(f"{result['total']} findings · page {int(page)} of {pages}")
    items = result["items"]
    if not items:
        st.info("No findings match these filters.")
        return
    st.dataframe(presenters.finding_rows(items), hide_index=True)
    chosen = st.selectbox("Finding", items, format_func=presenters.finding_label)
    if chosen is not None:
        _detail(ctx, chosen)
