"""A fake `DashboardApi` that records calls and returns canned responses."""

from collections.abc import Mapping
from typing import Any

from dashboard.api_client import ApiError, DownloadedScript, Json, Params

FINDING: Json = {
    "id": 7,
    "rule_id": "idle_vm",
    "provider": "aws",
    "resource_id": "i-0abc",
    "resource_type": "vm",
    "region": "us-east-1",
    "currency": "USD",
    "est_monthly_savings": "70.50",
    "confidence": "high",
    "evidence": ["avg CPU 1.2% over 14 days"],
    "status": "open",
    "created_at": "2026-12-01T00:00:00Z",
    "updated_at": "2026-12-01T00:00:00Z",
    "allowed_actions": ["approve", "ignore"],
}
APPROVED: Json = {**FINDING, "id": 8, "status": "approved", "allowed_actions": ["reopen"]}


def findings(count: int) -> list[Json]:
    """`count` open findings with ids 1..count."""
    return [{**FINDING, "id": number, "resource_id": f"i-{number:04d}"} for number in range(1, count + 1)]


SUMMARY: Json = {
    "findings_by_status": {"open": 10, "approved": 2, "ignored": 1},
    "currencies": [
        {
            "currency": "USD",
            "total_spend": "1234.5",
            "period_start": "2026-10-01",
            "period_end": "2026-11-30",
            "potential_monthly_savings": "300",
            "approved_monthly_savings": "70.5",
            "breakdowns": {
                "rule": [{"key": "idle_vm", "findings": 2, "monthly_savings": "70.5"}],
                "provider": [{"key": "aws", "findings": 2, "monthly_savings": "70.5"}],
                "region": [{"key": None, "findings": 2, "monthly_savings": "70.5"}],
            },
        }
    ],
}
PLAN: Json = {
    "steps": [
        {
            "title": "Stop",
            "cli": "aws ec2 stop-instances --instance-ids i-0abc",
            "sdk": "ec2.stop_instances()",
            "is_destructive": False,
            "is_commented": False,
        },
    ]
}
ANALYSIS: Json = {
    "reference_date": "2026-11-30",
    "resources_analyzed": 40,
    "findings_total": 13,
    "findings_by_rule": {"idle_vm": {"high": 2, "suspected": 1}},
    "failures": [{"rule_id": "old_snapshot", "resource_id": "snap-1", "error": "KeyError"}],
}

SYNC_REPORT: Json = {
    "window": {"start": "2026-11-01", "end": "2026-12-06"},
    "sources": [
        {
            "source": "aws_s3_cur",
            "provider": "aws",
            "error": None,
            "files": [
                {"name": "202611/report-1.csv.gz", "status": "ingested", "accepted_rows": 120, "error": None},
                {"name": "202610/report-1.csv.gz", "status": "unchanged", "accepted_rows": 0, "error": None},
            ],
        },
        {"source": "azure_cost_details", "provider": "azure", "error": "Azure authentication failed", "files": []},
    ],
}
AWS_SOURCE: Json = {"name": "aws_s3_cur", "provider": "aws"}
RULE: Json = {
    "rule_id": "old_snapshot",
    "is_enabled": True,
    "params": [
        {"name": "max_age_days", "value": 90.0, "default": 90.0, "is_integer": True, "minimum": 0.0,
         "is_minimum_exclusive": True, "maximum": None},
    ],
    "updated_by": None,
    "updated_at": None,
}  # fmt: skip
VM_RULE: Json = {
    "rule_id": "idle_vm",
    "is_enabled": False,
    "params": [
        {"name": "cpu_threshold_pct", "value": 3.0, "default": 5.0, "is_integer": False, "minimum": 0.0,
         "is_minimum_exclusive": True, "maximum": 100.0},
    ],
    "updated_by": "bob",
    "updated_at": "2026-12-06T09:30:00Z",
}  # fmt: skip
EXECUTION: Json = {
    "is_dry_run": False,
    "runs": [
        {"finding_id": 8, "outcome": "succeeded", "message": "all 1 command(s) succeeded",
         "steps": [{"title": "Delete the snapshot", "command": "aws ec2 delete-snapshot --snapshot-id snap-1",
                    "exit_code": 0, "output": "ok\n"}]},
        {"finding_id": 9, "outcome": "skipped", "message": "already executed on 2026-12-06 09:00 UTC", "steps": []},
    ],
}  # fmt: skip
UPLOAD: Json = {
    "id": 1,
    "provider": "aws",
    "kind": "billing",
    "filename": "aws_billing.csv",
    "file_sha256": "ab" * 32,
    "row_count": 120,
    "rejected_rows": 0,
    "uploaded_at": "2026-12-06T09:30:00Z",
}
UPLOAD_REPORT: Json = {
    "upload": UPLOAD,
    "source_format": "aws_cur_legacy",
    "accepted_rows": 120,
    "skipped_rows": 2,
    "rejected_rows": 0,
    "rejected_samples": [],
}


class FakeApi:
    """Records `(method, *args)` in `calls`; `errors[method]` makes that method raise."""

    def __init__(
        self, findings: list[Json] | None = None, summary: Json | None = None, sources: list[Json] | None = None
    ) -> None:
        self.calls: list[tuple[Any, ...]] = []  # reason: heterogeneous call arguments
        self.errors: dict[str, ApiError] = {}
        self.findings = [FINDING] if findings is None else findings
        self.summary_body = SUMMARY if summary is None else summary
        self.sources = sources or []
        self.uploads: list[Json] = [UPLOAD]
        self.rules: list[Json] = [RULE, VM_RULE]

    def _record(self, method: str, *args: Any) -> None:  # reason: as above
        self.calls.append((method, *args))
        if method in self.errors:
            raise self.errors[method]

    def health(self) -> Json:
        self._record("health")
        return {"status": "ok"}

    def list_uploads(self, limit: int) -> Json:
        self._record("list_uploads", limit)
        return {"items": self.uploads[:limit], "total": len(self.uploads), "limit": limit, "offset": 0}

    def summary(self) -> Json:
        self._record("summary")
        return self.summary_body

    def list_findings(self, filters: Params, limit: int, offset: int) -> Json:
        self._record("list_findings", dict(filters), limit, offset)
        page = self.findings[offset : offset + limit]
        return {"items": page, "total": len(self.findings), "limit": limit, "offset": offset}

    def get_finding(self, finding_id: int) -> Json:
        self._record("get_finding", finding_id)
        audit = [
            {
                "at": "2026-12-02T00:00:00Z",
                "actor": "bob",
                "action": "ignore",
                "from_status": "open",
                "to_status": "ignored",
                "note": None,
            }
        ]
        return {"finding": next(f for f in self.findings if f["id"] == finding_id), "audit": audit}

    def remediation_plan(self, finding_id: int) -> Json:
        self._record("remediation_plan", finding_id)
        return PLAN

    def sync_sources(self) -> Json:
        self._record("sync_sources")
        return {"sources": self.sources}

    def sync(self, sources: list[str] | None, lookback_days: int | None) -> Json:
        self._record("sync", sources, lookback_days)
        return SYNC_REPORT

    def run_analysis(self) -> Json:
        self._record("run_analysis")
        return ANALYSIS

    def script(self, script_format: str) -> DownloadedScript:
        self._record("script", script_format)
        content = b"#!/usr/bin/env bash\necho dry-run\n"
        return DownloadedScript(f"cco-remediation.{script_format}", "text/plain", content)

    def upload(self, filename: str, content: bytes, kind: str | None, provider: str | None) -> Json:
        self._record("upload", filename, kind, provider)
        return UPLOAD_REPORT

    def list_rules(self) -> Json:
        self._record("list_rules")
        return {"items": self.rules}

    def save_rule(self, rule_id: str, is_enabled: bool, params: Mapping[str, float], actor: str) -> Json:
        self._record("save_rule", rule_id, is_enabled, dict(params), actor)
        return next(rule for rule in self.rules if rule["rule_id"] == rule_id)

    def reset_rule(self, rule_id: str) -> Json:
        self._record("reset_rule", rule_id)
        return next(rule for rule in self.rules if rule["rule_id"] == rule_id)

    def execute(self, finding_ids: list[int], is_dry_run: bool, confirm: str | None, actor: str) -> Json:
        self._record("execute", finding_ids, is_dry_run, confirm, actor)
        if is_dry_run:
            return {"is_dry_run": True, "runs": [{**EXECUTION["runs"][0], "outcome": "dry_run"}]}
        return EXECUTION

    def act(self, finding_id: int, action: str, actor: str, note: str | None) -> Json:
        self._record("act", finding_id, action, actor, note)
        return {"finding": {**FINDING, "status": "approved"}, "audit": []}
