"""What every page receives: the API (as a Protocol, so tests can fake it), settings and the actor."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from dashboard.api_client import DownloadedScript, Json, Params
from dashboard.config import DashboardSettings


class DashboardApi(Protocol):
    """The review calls the pages use (implemented by `ApiClient`)."""

    def health(self) -> Json:
        """Liveness of the API."""
        ...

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

    def script(self, script_format: str) -> DownloadedScript:
        """Remediation script for approved findings."""
        ...

    def execute(self, finding_ids: list[int], is_dry_run: bool, confirm: str | None, actor: str) -> Json:
        """Run (or dry-run) approved findings' commands (ADR 0004)."""
        ...

    def act(self, finding_id: int, action: str, actor: str, note: str | None) -> Json:
        """Approve, ignore or reopen a finding."""
        ...


class DataApi(Protocol):
    """Uploads and the analysis run (implemented by `DataClient`)."""

    def upload(self, filename: str, content: bytes, kind: str | None, provider: str | None) -> Json:
        """Upload an export file (kind and provider detected when None)."""
        ...

    def list_uploads(self, limit: int) -> Json:
        """The newest uploads."""
        ...

    def run_analysis(self) -> Json:
        """Run the rule engine."""
        ...


class RulesApi(Protocol):
    """The rule customization calls the Rules page makes."""

    def list_rules(self) -> Json:
        """Every rule with its effective settings."""
        ...

    def save_rule(self, rule_id: str, is_enabled: bool, params: Mapping[str, float], actor: str) -> Json:
        """Save one rule's settings."""
        ...

    def reset_rule(self, rule_id: str) -> Json:
        """Back to the configured defaults."""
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
    data: DataApi
    sync: SyncApi
    rules: RulesApi
    settings: DashboardSettings
    actor: str
    navigate: Callable[[str], None]  # switch to another page by its key (`PageSpec.key` in the shell)
