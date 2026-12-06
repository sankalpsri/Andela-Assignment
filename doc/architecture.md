# Architecture

> Status: **Approved.** Brief: [../ARCHITECTURE.md](../ARCHITECTURE.md). Decisions: [ADR 0001](adr/0001-baseline-architecture.md), [ADR 0002](adr/0002-inputs-confidence-and-generate-only.md), [ADR 0003](adr/0003-read-only-cloud-ingestion.md), [ADR 0004](adr/0004-execute-approved-remediation.md).

## Stack
| Concern | Choice |
|---|---|
| Dependencies and venv | uv (`pyproject.toml` + `uv.lock`; pinned `requirements*.txt` exported) |
| API | FastAPI + Pydantic v2, `/api/v1`, OpenAPI at `/docs` |
| Database | SQLAlchemy 2. SQLite by default; Postgres by changing `DATABASE_URL` |
| Dashboard | Streamlit (API client only) |
| Configuration | pydantic-settings: env, then `.env`, then `config/defaults.yaml` |
| Cloud billing sync (optional) | boto3 (S3) and azure-identity + httpx2 (Cost Details REST API); `cloud` extra; read-only, manual only (ADR 0003) |
| Logging | structlog JSON, correlation ID, redaction of secrets |
| Quality | pytest + coverage (≥ 95 %), ruff (incl. docstrings), mypy (strict), bandit, pip-audit, detect-secrets; AGENTS rules checked by `tests/quality` |

## Flow
```
Upload ─► Reader (CSV|JSON) ─► Normalizer (AWS CUR | Azure cost | describe-volumes | az disk list | metrics)
       ─► DB (line_items, inventory, metrics) ─► Rule engine ─► Findings ─► Human approval ─► Script generator

"Sync now" (dashboard) ─► POST /api/v1/sync ─► SyncService ─► BillingSource (AWS S3 CUR | Azure Cost Details)
       ─► fetched files ─► UploadService.ingest (same path as an upload; re-synced files are "unchanged")
```

## Layers
| Path | Contents |
|---|---|
| `app/api/` | Routes (`health`, `uploads`, `analysis`, `findings`, `remediation`, `summary`), pagination, `security` (API key), `actor` (X-Actor), dependencies, `CorrelationIdMiddleware`, RFC 7807 error handlers (`errors.py`) |
| `app/core/` | `enums`, `records` (normalized data), `interfaces` (Protocols), `errors`, `time`. `ingestion/` (schema config, readers, `MappedNormalizer`, `ResourceTypeClassifier`, registries, `UploadService`). `rules/` (`UsageAggregator`, resource profiles, evidence strategies, `EvidenceRule`, rule catalog, `RuleEngine`, `AnalysisService`). `findings/` (transition config, `FindingService`, `SummaryService`). `paging` (`Page`). `remediation/` (template config, `TemplateGenerator`, `GeneratorRegistry`, shell and Python script renderers, `RemediationService`). `sync/` (`BillingSource` and `Ingestor` Protocols, `SyncService`). Ingestion readers include `GzipReader` (`.csv.gz` / `.json.gz`). **No framework imports.** |
| `app/db/` | `Database` (engine, `session_scope` unit of work, dialect profiles), ORM `models`, portable `types`, `upsert` (portable bulk upsert), `repositories` (uploads, record sinks), `analysis_repositories` (data source, findings upsert), `finding_repositories` (finding store, audit trail, spend), `unit_of_work` (generic `SqlUnitOfWork[T]`) |
| `app/providers/` | Cloud adapters implementing the core `BillingSource` Protocol (ADR 0003): `aws_s3_cur` (`AwsCurS3Source`, behind a small `S3Client` Protocol), `azure_cost_details` (`AzureCostDetailsSource`: request, poll, download), `resilience` (tenacity retries for transient errors, capped reads). SDK errors become `ProviderError` / `ProviderTimeoutError`. Also `command_runner` (`SubprocessRunner`, the `CommandRunner` port for executing approved remediation, ADR 0004: argv lists, no shell, timeout). No HTTP routes, SQL or UI |
| `app/schemas/` | Pydantic `Create`/`Read` DTOs |
| `app/config/` | `settings.py` (typed, YAML defaults), `logging.py` (structlog), `ingestion.py` and `remediation.py` (load `config/ingestion_schemas.yaml` and `config/remediation_templates.yaml`) |
| `app/bootstrap.py` | Composition root (`Container`: settings, database, clock and `Services`: uploads, analysis, findings, summary, remediation, sync). `SOURCE_BUILDERS` builds a billing source only when its key setting is set (`SYNC__AWS__BUCKET`, `SYNC__AZURE__SCOPE`); SDKs are imported lazily |
| `dashboard/` | Streamlit app, an API client only (never imports `app`): `config` (own settings, `config/dashboard.yaml`), `api_client` (`ApiClient`, `DataClient`, `SyncClient` and `RulesClient` over one connection pool: httpx2, timeouts, tenacity retries for idempotent calls, `ApiError`), `context` (`DashboardApi`, `DataApi`, `SyncApi` and `RulesApi` Protocols, `PageContext`), `presenters` (pure formatting), `views/` (Overview, Upload, Findings, Scripts, Rules), `shell` (`st.navigation` with one URL per page, API status, error boundary), `app.py` (entry point). Details: [features/dashboard.md](features/dashboard.md) |
| `scripts/` | `generate_samples.py` + `sample_generator/`, `elapsed.py`, `run_api.ps1`, `run_dashboard.ps1`, `check.ps1` (all quality gates), `scan_secrets.py` |
| `tests/` | `unit`, `integration`, `api`, `dashboard`, `quality` (layer rules, size limits, docs consistency) |

## Persistence
- `Database.session_scope()` is the unit of work: it commits on success, rolls back and raises `PersistenceError` on failure, and always closes.
- SQLite specifics (pragmas, `check_same_thread`, creating the DB directory) are chosen from a dialect-profile map.
- Tables are created at startup by `build_container`.
- Ingestion writes through core ports (`UnitOfWork`, `UploadRepository`, `RecordSink`) implemented in `app/db`. One upload is one transaction. Rows are bulk-upserted (`INSERT … ON CONFLICT DO UPDATE`, chosen per dialect from a map) on the natural key, so overlapping exports don't duplicate (R6).
- Data model: [features/data-model.md](features/data-model.md). Ingestion: [features/ingestion.md](features/ingestion.md).

## Analysis
`AnalysisService.run()` streams line items, inventory and metrics into per-resource profiles (one O(n) pass, dict joins), runs each enabled rule over the profiles of its resource types, and upserts findings on `(rule_id, provider, resource_id)` keeping status and `created_at`. A rule is an ordered chain of evidence strategies; the first strategy with an opinion decides. Details: [features/rule-engine.md](features/rule-engine.md).

## Cloud billing sync
Manual only: the dashboard's **Sync now** button (shown only when the API reports a configured source) or `POST /api/v1/sync`. No schedule and no background job. `SyncService` asks each configured `BillingSource` for files in a look-back window and passes each file to `UploadService.ingest`, so format detection, validation, the duplicate guard and the R6 upsert are reused. A failing source or file is reported in the result and never stops the others. Cloud calls are read-only (ADR 0003). Details: [features/cloud-sync.md](features/cloud-sync.md).

## Remediation
Generated from templates (ADR 0002) and run on request for approved findings (ADR 0004: `ExecutionService` + `CommandRunner`, see [features/remediation-execution.md](features/remediation-execution.md)). Rule thresholds can be customized at runtime (`rule_overrides`, [features/rule-customization.md](features/rule-customization.md)); the analysis builds its rule engine from them on every run. A `GeneratorRegistry` maps (provider, resource type) to one of 8 `TemplateGenerator`s built from `config/remediation_templates.yaml`. The resource ID must fully match the kind's pattern; its parts fill `string.Template` steps with shell-quoted (CLI) or `repr` (SDK) values. Scripts for approved findings are rendered by a per-format renderer and print commands unless `DRY_RUN=0`. Details: [features/remediation.md](features/remediation.md).

## Findings lifecycle
`open → approved`, `open → ignored`, `approved → open`, `ignored → open`. Transitions are a configured map (`findings.transitions`). Every transition is a conditional update plus an append-only `audit_events` row with actor, note, time, `from_status` and `to_status`, in one transaction (R12, AGENTS §9). Details: [features/findings-workflow.md](features/findings-workflow.md). Only `approved` findings are exported in remediation scripts.

## Observability
- Every request gets a correlation ID. A well-formed `X-Request-ID` header is accepted; otherwise one is generated. It is echoed in the response header, bound to every log line, and included in error bodies.
- One `http_request` log event per request records method, path, status and `duration_ms`.
- Values under sensitive keys (`password`, `token`, `database_url`, …; the list is configuration) are masked in all logs, including stdlib loggers.

_Update this file whenever components or data flow change._
