"""Upload page: import export files (format detected per file), sync from the clouds, run the analysis."""

from collections.abc import Sequence
from typing import Protocol

import streamlit as st
import structlog

from dashboard import presenters
from dashboard.api_client import ApiError, Json
from dashboard.context import DataApi, PageContext, SyncApi
from dashboard.presenters import FileResult

logger = structlog.get_logger(__name__)

AUTO_DETECT = "auto-detect"
SYNC_SETUP = (
    "Cloud sync is not set up. To fetch billing exports with one click, install the cloud extra "
    "(`python -m uv sync --extra cloud`) and set `SYNC__AWS__BUCKET` (AWS) or `SYNC__AZURE__SCOPE` (Azure) "
    "for the API, then restart it. See the README section *Sync from cloud*."
)


class NamedFile(Protocol):
    """What the upload needs from a Streamlit `UploadedFile`."""

    @property
    def name(self) -> str:
        """File name as uploaded."""
        ...

    def getvalue(self) -> bytes:
        """File content."""
        ...


def _choice(value: str) -> str | None:
    return None if value == AUTO_DETECT else value


def upload_files(api: DataApi, files: Sequence[NamedFile], kind: str, provider: str) -> list[FileResult]:
    """Import every file; a rejected file is reported and the others still go through.

    `kind` and `provider` are `auto-detect` (the API detects them) or an explicit value.
    """
    results = []
    for file in files:
        try:
            report = api.upload(file.name, file.getvalue(), _choice(kind), _choice(provider))
        except ApiError as exc:  # recover: report this file and continue with the rest
            logger.warning("upload_rejected", status=exc.status)
            results.append(FileResult(file.name, None, exc.message))
            continue
        results.append(FileResult(file.name, report, None))
    return results


def _show_analysis(report: Json) -> None:
    st.success(presenters.analysis_summary(report))
    st.dataframe(presenters.analysis_rows(report), hide_index=True)
    for failure in report.get("failures", []):
        st.warning(f"{failure['rule_id']} failed on {failure['resource_id']}: {failure['error']}")


def _import_form(ctx: PageContext) -> None:
    with st.form("upload", clear_on_submit=True):
        files = st.file_uploader(
            f"Export files: billing, inventory or metrics (CSV or JSON, optionally .gz; up to "
            f"{ctx.settings.max_upload_mb} MB each). The type of each file is detected.",
            type=["csv", "json", "gz"],
            accept_multiple_files=True,
            max_upload_size=ctx.settings.max_upload_mb,  # same limit as the API, so files fail here, not after upload
        )
        with st.expander("Override detection (only if a file is not recognised)"):
            kind = st.selectbox("Kind", (AUTO_DETECT, *presenters.UPLOAD_KINDS))
            provider = st.selectbox("Provider", (AUTO_DETECT, *presenters.PROVIDERS))
        analyse = st.checkbox("Run the analysis after importing", value=ctx.settings.analyse_after_import)
        submitted = st.form_submit_button("Import files", type="primary")
    if submitted and files:
        _import(ctx, files, kind, provider, analyse)


def _import(ctx: PageContext, files: Sequence[NamedFile], kind: str, provider: str, analyse: bool) -> None:
    results = upload_files(ctx.data, files, kind, provider)
    labels = ctx.settings.labels
    is_clean = all(result.report for result in results)
    (st.success if is_clean else st.warning)(presenters.import_summary(results))
    st.dataframe(presenters.import_rows(results, labels.providers, labels.formats), hide_index=True)
    for result in results:
        if result.report and result.report["rejected_samples"]:
            st.caption(f"Rejected rows in {result.name}")
            st.dataframe(result.report["rejected_samples"], hide_index=True)
    if analyse and any(result.report for result in results):
        _show_analysis(ctx.data.run_analysis())


def available_sources(api: SyncApi) -> list[Json] | None:
    """Configured billing sources (empty: not set up); None when the API cannot tell."""
    try:
        return list(api.sync_sources()["sources"])
    except ApiError as exc:  # recover: availability unknown → the section says so
        logger.warning("sync_sources_unavailable", status=exc.status)
        return None


def _cloud_sync(ctx: PageContext) -> None:
    st.subheader("Sync from cloud")
    sources = available_sources(ctx.sync)
    if sources is None:
        st.caption("Cloud sync status is unavailable: the API did not answer.")
        return
    if not sources:
        st.info(SYNC_SETUP)
        st.button("Sync now", key="sync_now", disabled=True)
        return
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
    st.caption("Runs every enabled rule over all imported data. Safe to re-run: reviews are kept.")
    if st.button("Run analysis", key="run_analysis"):
        _show_analysis(ctx.data.run_analysis())


def _history(ctx: PageContext) -> None:
    st.subheader("Recent uploads")
    page = ctx.data.list_uploads(ctx.settings.recent_uploads)
    if not page["items"]:
        st.caption("Nothing imported yet.")
        return
    st.dataframe(presenters.upload_history_rows(page["items"], ctx.settings.labels.providers), hide_index=True)
    st.caption(f"Showing the newest {len(page['items'])} of {page['total']} uploads.")


def render(ctx: PageContext) -> None:
    """Render the import form, cloud sync, the analysis button and the recent uploads.

    Raises:
        ApiError: when an API call fails (shown by the app's error boundary).
    """
    _import_form(ctx)
    _cloud_sync(ctx)
    _analysis(ctx)
    _history(ctx)
