"""Upload page: send billing, inventory or metrics files, then run the analysis."""

import streamlit as st

from dashboard import presenters
from dashboard.context import PageContext

AUTO_DETECT = "auto-detect"


def _upload_form(ctx: PageContext) -> None:
    with st.form("upload", clear_on_submit=True):
        files = st.file_uploader("Export files (CSV or JSON)", type=["csv", "json"], accept_multiple_files=True)
        kind = st.selectbox("Kind", presenters.UPLOAD_KINDS)
        provider = st.selectbox("Provider", (AUTO_DETECT, *presenters.PROVIDERS))
        submitted = st.form_submit_button("Upload")
    if not submitted or not files:
        return
    for file in files:
        report = ctx.api.upload(file.name, file.getvalue(), kind, None if provider == AUTO_DETECT else provider)
        st.success(presenters.upload_summary(report))
        if report["rejected_samples"]:
            st.dataframe(report["rejected_samples"], hide_index=True)


def _analysis(ctx: PageContext) -> None:
    st.subheader("Analysis")
    st.caption("Runs every enabled rule over all uploaded data. Safe to re-run: reviews are kept.")
    if not st.button("Run analysis"):
        return
    report = ctx.api.run_analysis()
    st.success(presenters.analysis_summary(report))
    st.dataframe(presenters.analysis_rows(report), hide_index=True)
    for failure in report.get("failures", []):
        st.warning(f"{failure['rule_id']} failed on {failure['resource_id']}: {failure['error']}")


def render(ctx: PageContext) -> None:
    """Render the upload form and the analysis button.

    Raises:
        ApiError: when an API call fails (shown by the app's error boundary).
    """
    _upload_form(ctx)
    _analysis(ctx)
