"""Scripts page: see what will be exported, then download the remediation script in one click."""

import streamlit as st

from dashboard import presenters
from dashboard.context import PageContext
from dashboard.presenters import FindingLabels

CODE_LANGUAGE = {"sh": "bash", "py": "python"}  # syntax highlighting per script format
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


def _included(ctx: PageContext, overview: str) -> None:
    st.subheader("Included in the script")
    st.markdown(f"**{overview}**")
    size = ctx.settings.page_size
    page = ctx.api.list_findings({"status": "approved"}, size, 0)
    st.dataframe(presenters.export_rows(page["items"], _labels(ctx)), hide_index=True)
    if page["total"] > len(page["items"]):
        st.caption(f"Showing {len(page['items'])} of {page['total']}; the script includes all of them.")


def render(ctx: PageContext) -> None:
    """Show the approved findings, then offer the `.sh` or `.py` script as a direct download.

    Raises:
        ApiError: when an API call fails (shown by the app's error boundary).
    """
    overview = presenters.approved_overview(ctx.api.summary())
    if overview is None:
        _nothing_approved(ctx)
        return
    st.warning(DRY_RUN_NOTICE)
    _included(ctx, overview)
    script_format = st.radio(
        "Format", presenters.SCRIPT_FORMATS, horizontal=True, format_func=presenters.SCRIPT_FORMAT_LABELS.__getitem__
    )
    script = ctx.api.script(script_format)
    label = f"Download {script.filename}"
    st.download_button(label, script.content, script.filename, script.media_type, on_click="ignore", type="primary")
    with st.expander("Preview the script"):
        st.code(script.content.decode("utf-8"), language=CODE_LANGUAGE[script_format])
