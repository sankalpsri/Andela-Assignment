"""What every page receives: the API (as a Protocol, so tests can fake it), settings and the actor."""

from dataclasses import dataclass
from typing import Protocol

from dashboard.api_client import DownloadedScript, Json, Params
from dashboard.config import DashboardSettings


class DashboardApi(Protocol):
    """The API calls the pages use (implemented by `ApiClient`)."""

    def summary(self) -> Json:
        """Savings summary."""
        ...

    def list_findings(self, filters: Params, limit: int, offset: int) -> Json:
        """A page of findings."""
        ...

    def get_finding(self, finding_id: int) -> Json:
        """A finding with its audit trail."""
        ...

    def remediation_plan(self, finding_id: int) -> Json:
        """Generated steps for a finding."""
        ...

    def run_analysis(self) -> Json:
        """Run the rule engine."""
        ...

    def script(self, script_format: str) -> DownloadedScript:
        """Remediation script for approved findings."""
        ...

    def upload(self, filename: str, content: bytes, kind: str, provider: str | None) -> Json:
        """Upload an export file."""
        ...

    def act(self, finding_id: int, action: str, actor: str, note: str | None) -> Json:
        """Approve, ignore or reopen a finding."""
        ...


class SyncApi(Protocol):
    """The cloud billing sync calls (implemented by `SyncClient`)."""

    def sync_sources(self) -> Json:
        """Configured billing sources."""
        ...

    def sync(self, sources: list[str] | None, lookback_days: int | None) -> Json:
        """Fetch billing exports from the configured clouds."""
        ...


@dataclass(frozen=True, slots=True)
class PageContext:
    """Dependencies of a page."""

    api: DashboardApi
    sync: SyncApi
    settings: DashboardSettings
    actor: str
