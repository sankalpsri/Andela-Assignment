# API Overview

The source of truth is the generated OpenAPI spec at `/docs` (Swagger) and `/openapi.json`.
Base path: `/api/v1`. When `SECURITY__API_KEY` is set, every route except `/health` needs the `X-API-Key` header (401 otherwise). Errors use an RFC 7807-style body: `type`, `title`, `status`, `detail`, `correlation_id`.

| Method | Path | Description | Feature doc |
|---|---|---|---|
| GET | `/api/v1/health` | Liveness: `{status, app, version, environment}`, no I/O | n/a |
| POST | `/api/v1/uploads` | Multipart: `file` (`.csv`/`.json`, optionally `.gz`), optional `kind` (`billing`\|`inventory`\|`metrics`; detected from the file's columns when omitted, 422 if they match more than one kind), optional `provider` (`aws`\|`azure`; checked against the detected format). Returns **201** with an upload report: `upload`, `source_format`, `accepted_rows`, `skipped_rows`, `rejected_rows`, `rejected_samples[{row_number, reason}]`. | [ingestion](features/ingestion.md) |
| GET | `/api/v1/uploads?limit=&offset=` | Newest first. Returns `{items, total, limit, offset}`. `limit` ≤ `PAGINATION__MAX_LIMIT`. | [ingestion](features/ingestion.md) |
| GET | `/api/v1/uploads/{id}` | One upload | [ingestion](features/ingestion.md) |

| GET | `/api/v1/findings?provider=&rule_id=&status=&confidence=&min_savings=&limit=&offset=` | Findings, largest savings first. `{items, total, limit, offset}`; each item has `currency`, `evidence` and `allowed_actions` (actions allowed from its status, from `findings.transitions`). | [findings-workflow](features/findings-workflow.md) |
| GET | `/api/v1/findings/{id}` | `{finding, audit: [{action, from_status, to_status, actor, note, at}]}`, audit oldest first. 404 if unknown. | [findings-workflow](features/findings-workflow.md) |
| POST | `/api/v1/findings/{id}/approve` · `/ignore` · `/reopen` | Header `X-Actor` (required, R12); optional body `{"note": "..."}`. Returns the finding with its audit trail. 409 when the transition isn't allowed from the current status; 422 for a missing actor, unknown action or note > 2000 chars. | [findings-workflow](features/findings-workflow.md) |
| GET | `/api/v1/findings/{id}/remediation` | Generated steps for one finding: `{finding_id, rule_id, provider, resource_type, resource_id, confidence, est_monthly_savings, currency, steps: [{title, cli, sdk, is_destructive, is_commented}]}`. Nothing is run. 404 unknown finding; 422 unsupported kind, invalid resource ID or region. | [remediation](features/remediation.md) |
| POST | `/api/v1/remediation/execute` | Run the generated CLI commands of approved findings on the API host (ADR 0004). Header `X-Actor`; body `{finding_ids: [int], dry_run: bool, confirm?: str}` (extra fields rejected). A live run needs `confirm` equal to `EXECUTION__CONFIRM_PHRASE`. Returns `{is_dry_run, runs: [{finding_id, outcome: succeeded\|failed\|skipped\|dry_run, message, steps: [{title, command, exit_code, output}]}]}`. Non-approved or already executed findings are skipped; a failing command stops that finding only. 422 when disabled, unconfirmed, empty or over `EXECUTION__MAX_FINDINGS`. | [remediation-execution](features/remediation-execution.md) |
| GET | `/api/v1/rules` | Every rule with its effective settings: `{items: [{rule_id, is_enabled, params: [{name, value, default, is_integer, minimum, is_minimum_exclusive, maximum}], updated_by, updated_at}]}`. | [rule-customization](features/rule-customization.md) |
| PUT | `/api/v1/rules/{id}` | Save a rule's settings: header `X-Actor`, body `{is_enabled: bool, params?: {name: number}}`; parameters left out keep their value. Applied from the next analysis run. 404 unknown rule; 422 unknown parameter or value out of range. | [rule-customization](features/rule-customization.md) |
| DELETE | `/api/v1/rules/{id}` | Reset a rule to the configured defaults. 404 unknown rule. | [rule-customization](features/rule-customization.md) |
| GET | `/api/v1/remediation/script?format=sh\|py` | Download (`Content-Disposition: attachment`) a script for **approved** findings only, dry-run by default (`DRY_RUN=0` to execute). Findings that can't be generated are listed as skipped in its header. 422 when nothing is approved or nothing could be generated. | [remediation](features/remediation.md) |
| GET | `/api/v1/summary` | `{findings_by_status, currencies: [{currency, total_spend, period_start, period_end, potential_monthly_savings, approved_monthly_savings, breakdowns: {rule, provider, region: [{key, findings, monthly_savings}]}}]}`. Currencies are never added together (R10). | [findings-workflow](features/findings-workflow.md) |
| POST | `/api/v1/analysis/run` | Run all enabled rules over everything uploaded and upsert the findings (re-runnable; status kept). Returns `{reference_date, resources_analyzed, findings_total, findings_by_rule: {rule_id: {high, suspected}}, failures: [{rule_id, resource_id, error}]}`. A failing rule never fails the request. 503 on database failure. | [rule-engine](features/rule-engine.md) |
| GET | `/api/v1/sync/sources` | Configured billing sources `{sources: [{name, provider}]}`: `aws_s3_cur` when `SYNC__AWS__BUCKET` is set, `azure_cost_details` when `SYNC__AZURE__SCOPE` is set. Empty means sync is off (the dashboard hides its button). | [cloud-sync](features/cloud-sync.md) |
| POST | `/api/v1/sync` | Manual billing sync (no schedule). Optional body `{sources?: [name], lookback_days?: int}`. Fetches recent billing files read-only and ingests them like uploads. Returns `{window: {start, end}, sources: [{source, provider, error, files: [{name, status: ingested\|unchanged\|failed, accepted_rows, error}]}]}`. A failing source is reported in its `error` and never fails the request. 422 when no source is configured, a source is unknown or `lookback_days` is out of range. | [cloud-sync](features/cloud-sync.md) |

### Upload errors
| Status | When |
|---|---|
| 409 | The same file (SHA-256) was already uploaded |
| 413 | File larger than `INGESTION__MAX_UPLOAD_MB` |
| 422 | Missing form fields, unsupported extension, empty or malformed file, unknown format, provider contradicts the detected format, `limit` above the maximum |
| 404 | `GET /uploads/{id}` for an unknown id |
| 503 | Database failure; the whole upload is rolled back |

Example:
```powershell
curl.exe -F "kind=billing" -F "file=@sample_data/aws_billing.csv" http://127.0.0.1:8000/api/v1/uploads
```
