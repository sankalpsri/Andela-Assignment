"""App shell: settings, API client, sidebar navigation and the error boundary."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

import streamlit as st
import structlog

from dashboard.api_client import ApiClient, ApiError, SyncClient, http_client
from dashboard.config import DashboardSettings
from dashboard.context import DashboardApi, PageContext, SyncApi
from dashboard.logging_setup import configure_logging
from dashboard.views import findings, overview, scripts, upload

logger = structlog.get_logger(__name__)

PAGES: dict[str, Callable[[PageContext], None]] = {
    "Overview": overview.render,
    "Upload": upload.render,
    "Findings": findings.render,
    "Scripts": scripts.render,
}
API_SLOT = "dashboard_api"  # session_state slots; tests put fakes here
SYNC_SLOT = "dashboard_sync"
# Expected client errors (bad state or input) are warnings; everything else is an error.
_NOTICE_BY_STATUS: dict[int | None, Callable[[str], object]] = {404: st.warning, 409: st.warning, 422: st.warning}


@st.cache_resource
def load_settings() -> DashboardSettings:
    """Settings, validated once per process (fails fast on bad config); also configures logging."""
    settings = DashboardSettings()  # values come from env and YAML
    configure_logging(settings.logging)
    return settings


@st.cache_resource
def _shared_clients() -> tuple[ApiClient, SyncClient]:
    settings = load_settings()
    http = http_client(settings)  # one connection pool for both clients
    return ApiClient.from_settings(settings, http), SyncClient.from_settings(settings, http)


def current_api() -> DashboardApi:
    """The injected API if any (tests), else the process-wide client."""
    injected: DashboardApi | None = st.session_state.get(API_SLOT)
    return injected if injected is not None else _shared_clients()[0]


def current_sync() -> SyncApi:
    """The injected sync API if any (tests), else the process-wide client."""
    injected: SyncApi | None = st.session_state.get(SYNC_SLOT)
    return injected if injected is not None else _shared_clients()[1]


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
    actor = st.sidebar.text_input(
        "Acting as",
        value=settings.actor or "",
        placeholder="Your name or email",
        help="Recorded in the audit trail with every approve, ignore or reopen.",
    )
    st.title(page)
    with error_boundary():
        PAGES[page](PageContext(current_api(), current_sync(), settings, actor.strip()))
