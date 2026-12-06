"""App shell: settings, API clients, page navigation (one URL per page), API status and the error boundary."""

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial

import streamlit as st
import structlog

from dashboard import presenters
from dashboard.api_client import ApiClient, ApiError, DataClient, RulesClient, SyncClient, http_client
from dashboard.config import DashboardSettings
from dashboard.context import DashboardApi, DataApi, PageContext, RulesApi, SyncApi
from dashboard.logging_setup import configure_logging
from dashboard.views import findings, overview, rules, scripts, upload

logger = structlog.get_logger(__name__)

API_SLOT = "dashboard_api"  # session_state slots; tests put fakes here
DATA_SLOT = "dashboard_data"
SYNC_SLOT = "dashboard_sync"
RULES_SLOT = "dashboard_rules"
NAV_SLOT = "dashboard_nav"  # a page key to switch to at the start of the next run (tests, deep links)
# Expected client errors (bad state or input) are warnings; everything else is an error.
_NOTICE_BY_STATUS: dict[int | None, Callable[[str], object]] = {404: st.warning, 409: st.warning, 422: st.warning}


@dataclass(frozen=True, slots=True)
class PageSpec:
    """One page: URL path, title, renderer and which status count its menu label shows."""

    key: str
    title: str
    render: Callable[[PageContext], None]
    count_status: str | None


PAGES = (
    PageSpec("overview", "Overview", overview.render, None),
    PageSpec("upload", "Upload", upload.render, None),
    PageSpec("findings", "Findings", findings.render, "open"),
    PageSpec("scripts", "Scripts", scripts.render, "approved"),
    PageSpec("rules", "Rules", rules.render, None),
)


@dataclass(frozen=True, slots=True)
class Clients:
    """The API clients over one connection pool."""

    api: ApiClient
    data: DataClient
    sync: SyncClient
    rules: RulesClient


@st.cache_resource
def load_settings() -> DashboardSettings:
    """Settings, validated once per process (fails fast on bad config); also configures logging."""
    settings = DashboardSettings()  # values come from env and YAML
    configure_logging(settings.logging)
    return settings


@st.cache_resource
def _shared_clients() -> Clients:
    settings = load_settings()
    http = http_client(settings)  # one connection pool for all clients
    return Clients(
        ApiClient.from_settings(settings, http),
        DataClient.from_settings(settings, http),
        SyncClient.from_settings(settings, http),
        RulesClient.from_settings(settings, http),
    )


def current_api() -> DashboardApi:
    """The injected API if any (tests), else the process-wide client."""
    injected: DashboardApi | None = st.session_state.get(API_SLOT)
    return injected if injected is not None else _shared_clients().api


def current_data() -> DataApi:
    """The injected data API if any (tests), else the process-wide client."""
    injected: DataApi | None = st.session_state.get(DATA_SLOT)
    return injected if injected is not None else _shared_clients().data


def current_sync() -> SyncApi:
    """The injected sync API if any (tests), else the process-wide client."""
    injected: SyncApi | None = st.session_state.get(SYNC_SLOT)
    return injected if injected is not None else _shared_clients().sync


def current_rules() -> RulesApi:
    """The injected rules API if any (tests), else the process-wide client."""
    injected: RulesApi | None = st.session_state.get(RULES_SLOT)
    return injected if injected is not None else _shared_clients().rules


@contextmanager
def error_boundary() -> Iterator[None]:
    """Turn `ApiError` into a message on the page instead of a stack trace."""
    try:
        yield
    except ApiError as exc:  # translate: shown to the user, logged without body or secrets
        logger.warning("dashboard_api_error", status=exc.status)
        _NOTICE_BY_STATUS.get(exc.status, st.error)(exc.message)


def _status_counts(api: DashboardApi) -> Mapping[str, int]:
    """Finding counts per status for the menu labels; none when the API is unreachable."""
    try:
        counts: Mapping[str, int] = api.summary().get("findings_by_status", {})
    except ApiError as exc:  # recover: menu labels without counts; the page shows the error itself
        logger.warning("menu_counts_unavailable", status=exc.status)
        return {}
    return counts


def _api_status(api: DashboardApi) -> None:
    try:
        api.health()
    except ApiError as exc:  # recover: shown as a red badge in the sidebar
        logger.warning("api_unreachable", status=exc.status)
        st.sidebar.markdown(":red-badge[API unreachable]")
        return
    st.sidebar.markdown(":green-badge[API connected]")


def _render(spec: PageSpec, context: Callable[[], PageContext]) -> None:
    st.title(spec.title)
    with error_boundary():
        spec.render(context())


def _actor(settings: DashboardSettings) -> str:
    actor = st.sidebar.text_input(
        "Acting as",
        value=settings.actor or "",
        placeholder="Your name or email",
        help="Recorded in the audit trail with every approve, ignore or reopen.",
    )
    return actor.strip()


def main() -> None:
    """Build the pages, switch to a requested page if any, and render the current one."""
    settings = load_settings()
    st.set_page_config(page_title=settings.title, layout="wide")
    api = current_api()
    counts = _status_counts(api)
    pages: dict[str, st.Page] = {}

    def navigate(key: str) -> None:
        st.switch_page(pages[key])

    def context() -> PageContext:
        return PageContext(api, current_data(), current_sync(), current_rules(), settings, actor, navigate)

    for spec in PAGES:
        title = presenters.nav_title(spec.title, counts.get(spec.count_status or ""))
        page = st.Page(partial(_render, spec, context), title=title, url_path=spec.key, default=spec is PAGES[0])
        pages[spec.key] = page
    current = st.navigation(list(pages.values()))
    st.sidebar.title(settings.title)
    actor = _actor(settings)
    _api_status(api)
    if (target := st.session_state.pop(NAV_SLOT, None)) in pages:
        navigate(target)
    current.run()
