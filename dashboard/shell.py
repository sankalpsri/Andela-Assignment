"""App shell: settings, API client, sidebar navigation and the error boundary."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

import streamlit as st
import structlog

from dashboard.api_client import ApiClient, ApiError
from dashboard.config import DashboardSettings
from dashboard.context import DashboardApi, PageContext
from dashboard.logging_setup import configure_logging
from dashboard.views import findings, overview, scripts, upload

logger = structlog.get_logger(__name__)

PAGES: dict[str, Callable[[PageContext], None]] = {
    "Overview": overview.render,
    "Upload": upload.render,
    "Findings": findings.render,
    "Scripts": scripts.render,
}
API_SLOT = "dashboard_api"  # session_state slot; tests put a fake API here
# Expected client errors (bad state or input) are warnings; everything else is an error.
_NOTICE_BY_STATUS: dict[int | None, Callable[[str], object]] = {404: st.warning, 409: st.warning, 422: st.warning}


@st.cache_resource
def load_settings() -> DashboardSettings:
    """Settings, validated once per process (fails fast on bad config); also configures logging."""
    settings = DashboardSettings()  # values come from env and YAML
    configure_logging(settings.logging)
    return settings


@st.cache_resource
def _shared_client() -> ApiClient:
    return ApiClient.from_settings(load_settings())


def current_api() -> DashboardApi:
    """The injected API if any (tests), else the process-wide client."""
    injected: DashboardApi | None = st.session_state.get(API_SLOT)
    return injected if injected is not None else _shared_client()


@contextmanager
def error_boundary() -> Iterator[None]:
    """Turn `ApiError` into a message on the page instead of a stack trace."""
    try:
        yield
    except ApiError as exc:  # translate: shown to the user, logged without body or secrets
        logger.warning("dashboard_api_error", status=exc.status)
        _NOTICE_BY_STATUS.get(exc.status, st.error)(exc.message)


def main() -> None:
    """Render the selected page."""
    settings = load_settings()
    st.set_page_config(page_title=settings.title, layout="wide")
    st.sidebar.title(settings.title)
    page = st.sidebar.radio("Page", list(PAGES))
    actor = st.sidebar.text_input("Acting as", value=settings.actor, help="Recorded in the audit trail.")
    st.title(page)
    with error_boundary():
        PAGES[page](PageContext(current_api(), settings, actor.strip() or settings.actor))
