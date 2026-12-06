"""Upload page: send billing, inventory or metrics files, then run the analysis."""

from collections.abc import Sequence
from typing import Protocol

import streamlit as st
import structlog

from dashboard import presenters
from dashboard.api_client import ApiError, Json
from dashboard.context import DashboardApi, PageContext, SyncApi

logger = structlog.get_logger(__name__)

AUTO_DETECT = "auto-detect"


class NamedFile(Protocol):
    """What the upload needs from a Streamlit `UploadedFile`."""

    @property
    def name(self) -> str:
        """File name as uploaded."""
        ...

    def getvalue(self) -> bytes:
        """File content."""
        ...


def upload_files(api: DashboardApi, files: Sequence[NamedFile], kind: str, provider_choice: str) -> list[Json]:
    """Upload each file in order and return the reports.

    Raises:
        ApiError: on the first file the API rejects; earlier files stay uploaded.
    """
    provider = None if provider_choice == AUTO_DETECT else provider_choice
    return [api.upload(file.name, file.getvalue(), kind, provider) for file in files]


def _upload_form(ctx: PageContext) -> None:
    with st.form("upload", clear_on_submit=True):
        files = st.file_uploader(
            f"Export files (CSV or JSON, optionally .gz; up to {ctx.settings.max_upload_mb} MB each)",
            type=["csv", "json", "gz"],
            accept_multiple_files=True,
            max_upload_size=ctx.settings.max_upload_mb,  # same limit as the API, so files fail here, not after upload
        )
        kind = st.selectbox("Kind", presenters.UPLOAD_KINDS)
        provider = st.selectbox("Provider", (AUTO_DETECT, *presenters.PROVIDERS))
        submitted = st.form_submit_button("Upload")
    if not submitted or not files:
        return
    for report in upload_files(ctx.api, files, kind, provider):
        st.success(presenters.upload_summary(report))
        if report["rejected_samples"]:
            st.dataframe(report["rejected_samples"], hide_index=True)


def available_sources(api: SyncApi) -> list[Json]:
    """Configured billing sources; none (so no sync button) when the API cannot tell."""
    try:
        return list(api.sync_sources()["sources"])
    except ApiError as exc:  # recover: availability unknown → keep the sync section hidden
        logger.warning("sync_sources_unavailable", status=exc.status)
        return []


def _cloud_sync(ctx: PageContext) -> None:
    sources = available_sources(ctx.sync)
    if not sources:
        return  # hidden unless SYNC__AWS__BUCKET or SYNC__AZURE__SCOPE is set on the API (ADR 0003)
    st.subheader("Sync from cloud")
    st.caption(
        f"Fetches recent billing exports from {presenters.source_labels(sources)}. Files ingested before are skipped."
    )
    if not st.button("Sync now", key="sync_now"):
        return
    with st.spinner("Fetching billing exports…"):
        report = ctx.sync.sync(None, None)
    st.success(presenters.sync_summary(report))
    st.dataframe(presenters.sync_rows(report), hide_index=True)
    for message in presenters.sync_errors(report):
        st.warning(message)
    st.info("Run the analysis below to update the findings.")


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
    _cloud_sync(ctx)
    _analysis(ctx)
