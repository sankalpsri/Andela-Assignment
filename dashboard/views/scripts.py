"""Scripts page: every approved finding, the remediation script download, and running the commands (ADR 0004)."""

from collections.abc import Mapping
from typing import Any

import streamlit as st

from dashboard import presenters
from dashboard.api_client import Json
from dashboard.context import PageContext
from dashboard.presenters import FindingLabels

CODE_LANGUAGE = {"sh": "bash", "py": "python"}  # syntax highlighting per script format
TABLE_KEY = "approved_table"  # widget key of the approved findings table (row selection)
LIVE_WARNING = (
    "**Live run.** The commands run on the API host with its aws/az CLI login and change your cloud resources. "
    "Deletions cannot be undone."
)

type Item = Mapping[str, Any]  # reason: one finding as returned by the API
DRY_RUN_NOTICE = (
    "**Dry-run by default.** The script only prints the commands it would run. Review it, then run it with "
    "`DRY_RUN=0` to apply the changes. Destructive steps are marked, and VM deletion stays commented out."
)


def _labels(ctx: PageContext) -> FindingLabels:
    labels = ctx.settings.labels
    return FindingLabels(labels.rules, labels.providers, labels.resource_types, ctx.settings.resource_id_display_len)


def _nothing_approved(ctx: PageContext) -> None:
    st.info("No approved findings yet. Approve findings on the Findings page; only approved ones are exported.")
    if st.button("Review findings", key="go_findings", type="primary"):
        ctx.navigate("findings")


def _all_approved(ctx: PageContext) -> list[Item]:
    """Every approved finding, read page by page."""
    items: list[Item] = []
    while True:
        page = ctx.api.list_findings({"status": "approved"}, ctx.settings.page_size, len(items))
        items.extend(page["items"])
        if not page["items"] or len(items) >= page["total"]:
            return items


def _included(ctx: PageContext, overview: str) -> tuple[list[Item], int]:
    """The approved findings table; returns the target rows (the selected ones, else all) and the total."""
    st.subheader("Approved findings")
    st.markdown(f"**{overview}**")
    items = _all_approved(ctx)
    event = st.dataframe(
        presenters.export_rows(items, _labels(ctx)),
        hide_index=True,
        on_select="rerun",
        selection_mode="multi-row",
        key=TABLE_KEY,
    )
    selected = [items[index] for index in event["selection"]["rows"] if index < len(items)]
    return selected or items, len(items)


def _download(ctx: PageContext) -> None:
    st.subheader("Download the script")
    script_format = st.radio(
        "Format", presenters.SCRIPT_FORMATS, horizontal=True, format_func=presenters.SCRIPT_FORMAT_LABELS.__getitem__
    )
    script = ctx.api.script(script_format)
    label = f"Download {script.filename}"
    st.download_button(label, script.content, script.filename, script.media_type, on_click="ignore", type="primary")
    with st.expander("Preview the script"):
        st.code(script.content.decode("utf-8"), language=CODE_LANGUAGE[script_format])


def _confirmation(ctx: PageContext) -> tuple[bool, str | None]:
    """Dry run or live; for a live run, the typed confirmation phrase."""
    is_dry_run = st.checkbox(
        "Dry run: only list the commands", value=ctx.settings.execute_dry_run_default, key="execute_dry_run"
    )
    if is_dry_run:
        return True, None
    st.error(LIVE_WARNING)
    phrase = ctx.settings.execute_confirm_phrase
    return False, st.text_input(f"Type {phrase} to confirm", key="execute_confirm").strip()


def _show_report(report: Json) -> None:
    (st.success if not presenters.execution_problems(report) else st.warning)(presenters.execution_summary(report))
    for problem in presenters.execution_problems(report):
        st.caption(problem)
    st.dataframe(presenters.execution_rows(report), hide_index=True)


def _execute(ctx: PageContext, targets: list[Item], total: int) -> None:
    st.subheader("Execute")
    scope = "all approved findings" if len(targets) == total else "the selected findings"
    st.caption(
        f"Runs the generated commands of {scope} ({len(targets)}) one finding at a time; a failing command stops "
        "that finding only. Commented-out steps never run, and a finding that already ran is skipped. "
        "Select rows above to run only some."
    )
    is_dry_run, confirm = _confirmation(ctx)
    if not ctx.actor:
        st.warning("Enter your name under **Acting as** in the sidebar first. It is recorded in the audit trail.")
    is_ready = bool(ctx.actor) and (is_dry_run or confirm == ctx.settings.execute_confirm_phrase)
    label = "Dry run" if is_dry_run else f"Execute {len(targets)} findings"
    if not st.button(label, key="execute", type="primary", disabled=not is_ready):
        return
    with st.spinner("Running the commands…"):
        report = ctx.api.execute([item["id"] for item in targets], is_dry_run, confirm, ctx.actor)
    _show_report(report)


def render(ctx: PageContext) -> None:
    """Show every approved finding, the script download, and the Execute section.

    Raises:
        ApiError: when an API call fails (shown by the app's error boundary).
    """
    overview = presenters.approved_overview(ctx.api.summary())
    if overview is None:
        _nothing_approved(ctx)
        return
    targets, total = _included(ctx, overview)
    st.warning(DRY_RUN_NOTICE)
    _download(ctx)
    _execute(ctx, targets, total)
