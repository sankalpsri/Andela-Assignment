# Plan: Cloud Cost Optimizer & Remediation Engine (FinOps MVP)

## Context
> **Revision 2026-12-05:** R1, R4b, R6 and R12 from [risks.md](risks.md) were approved and folded into this plan.
> **Revision 2026-12-05 (2):** milestone-review decisions C1–C7 and G1–G5 were folded in. See [milestone-review.md](milestone-review.md) and [ADR 0002](adr/0002-inputs-confidence-and-generate-only.md).

**Brief:** ingest AWS and Azure **billing exports** (CSV/JSON), find **orphaned resources**, and **generate** the CLI commands and API logic that decommission them. Nothing is executed against a real cloud.

The repo holds only `AGENTS.md`, `doc/`, `prompts.md` and `.timer_start`, so all code is new. It must follow [AGENTS.md](../AGENTS.md): SOLID, no GOD classes, registries and strategies instead of if/else, nothing hardcoded, structured logging, exceptions handled by layer, a pre-implementation assessment per feature, and `doc/` kept current.

**User decisions:**
- **Inputs:** billing exports are required. Inventory and metrics uploads are optional and raise a finding's confidence to `high`.
- **Remediation:** generate only. Dry-run is the default, a snapshot is taken first, and only approved findings are exported.
- **Rules:** 4 rules (unattached disks, idle public IPs, idle VMs, old snapshots). Idle load balancers are left out of the MVP.
- **Tooling:** **uv** manages dependencies and the venv.

**Target:** about 5h 15m of build time. Elapsed at planning: 0h 43m.

## 1. Requirements → features
| Requirement | Feature |
|---|---|
| Ingest AWS/Azure billing exports (CSV/JSON) | Upload API, per-provider normalizers, one FOCUS-inspired schema |
| Identify orphaned resources | Rule engine: unattached disks, idle public IPs, idle VMs, old snapshots |
| Generate decommission CLI/API logic | Command templates per provider; dry-run default; snapshot first; script export of approved findings only |
| Python, API-first | FastAPI under `/api/v1`, OpenAPI at `/docs`; the dashboard is an API client only |
| Free database | SQLite through SQLAlchemy 2; switch to Postgres by changing `DATABASE_URL` |
| Dashboard | Streamlit: savings KPIs, findings, approve/ignore, script download |
| Dependency management | uv (`pyproject.toml` + `uv.lock`, a dev dependency group, `uv run …`) |

## 2. Architecture
```
Upload → Normalizer (AWS | Azure) → DB → Rule engine → Findings → Human approval → Script generator
```

| Layer | Contents | Rule |
|---|---|---|
| `app/api/` | Routers, dependencies, middleware (correlation ID), error handler that maps errors to RFC 7807 through a dispatch map | HTTP only |
| `app/core/` | Domain models, Protocols, errors, normalizers, rules, remediation, services | **Pure.** No FastAPI or SQLAlchemy imports. Services depend on repository Protocols. |
| `app/db/` | Engine and session (context manager), ORM models, repositories that implement the core Protocols | Translates `SQLAlchemyError` to `PersistenceError` |
| `app/schemas/` | Pydantic request and response DTOs (`extra="forbid"`, constraints) | Validation at the boundary |
| `app/config/` | pydantic-settings, structlog setup with redaction | No logic |
| `app/bootstrap.py` | Composition root: builds the registries from configuration and wires the dependencies | Only place objects are constructed |
| `dashboard/` | Streamlit pages plus an httpx `ApiClient` (timeouts, tenacity retries) | Talks to the API only |
| `tests/` | `unit/`, `integration/`, `api/` | |

## 3. Data model (SQLite, FOCUS-inspired names)
| Table | Columns (**bold** = added to the spec) |
|---|---|
| `uploads` | id, provider (**optional for inventory and metrics**: mixed-provider files carry the provider per row, C2), kind[billing\|inventory\|metrics], filename, row_count, uploaded_at, **file_sha256** (duplicate guard), **rejected_rows** |
| `line_items` | id, upload_id, provider, resource_id, resource_type, service_name, region, usage_type, charge_period_start, billed_cost (`Numeric`/`Decimal`), currency, **usage_quantity**, **usage_unit**, **account_id**, **tags (JSON)**. Unique on (provider, resource_id, usage_type, charge_period_start) with upsert, so the latest upload wins (R6) |
| `inventory` | provider, resource_id, resource_type, state, attached_to, created_at (+ **upload_id**), unique on (provider, resource_id) with upsert |
| `metrics` | provider, resource_id, avg_cpu_pct, period_days (+ **upload_id**), unique on (provider, resource_id) |
| `findings` | id, rule_id, provider, resource_id, est_monthly_savings, confidence[high\|suspected], evidence (JSON list), status[open\|approved\|ignored], **resource_type, region, created_at, updated_at**, unique on (rule_id, provider, resource_id) |
| `audit_events` | id, finding_id, action, note, at, **actor** (from the `X-Actor` header; the dashboard sends the configured user name) (R12) |

Indexes: `line_items(resource_id)`, `line_items(upload_id)`, `findings(status)`, `findings(rule_id)`.

**Status transitions** are a configured map: open→approved, open→ignored, approved→open, ignored→open. Each one writes an `audit_events` row that records the actor.

## 4. Ingestion (`app/core/ingestion/`)
- **`Normalizer` Protocol** (`can_handle(provider, kind, header) -> bool`, `normalize(stream) -> Iterator[record]`), with these implementations in a registry:
  - `AwsCurNormalizer`: CSV, CUR legacy columns (`lineItem/ResourceId`, `lineItem/UsageType`, `lineItem/UnblendedCost`, `product/region`, `resourceTags/*`) and CUR 2.0 (`line_item_resource_id`, …), plus a JSON array of the same records
  - `AzureCostNormalizer`: Cost Management export CSV (`ResourceId`, `MeterCategory`, `MeterSubCategory`, `MeterName`, `Quantity`, `CostInBillingCurrency`, `Date`, `ResourceLocation`, `Tags`) and Usage Details JSON (`value[].properties`)
  - `AwsDescribeVolumesNormalizer` (`aws ec2 describe-volumes` JSON) and `AzureDiskListNormalizer` (`az disk list` JSON): native inventory formats (C1)
  - `MetricsNormalizer`: CSV/JSON `provider, resource_id, avg_cpu_pct, period_days`, with mixed providers allowed
  - Azure resource IDs are lower-cased (G2). `resource_type` is derived from configured patterns (G3), and usage-type patterns allow region prefixes such as `EU-` (G5).
- **Column mappings** and the mapping from AWS usage types and Azure meters to `resource_type` and `service_name` live in `config/billing_schemas.yaml`. One generic mapper does the work, so a new export version is a config-only change.
- **File readers** (`CsvReader`, `JsonReader`) are picked by extension through a dispatch map. If the provider is not given, it is auto-detected by header signature.
- **Large files:** streamed in chunks (`INGESTION__CHUNK_SIZE`), with a cap on upload size. A bad row is counted and sampled in the upload report and never fails the whole file. The same file can't be uploaded twice (SHA-256 check, raising `ConflictError`). Overlapping exports with different hashes, such as month-to-date CUR files, are deduplicated by the line-item upsert, so the latest upload wins (R6).

## 5. Rule engine (`app/core/rules/`)
- `UsageAggregator`: one O(n) pass that builds a dict keyed by resource and produces a `ResourceProfile` (cost per usage category, active days, hours per day, first seen, average daily cost). It joins inventory and metrics through dict lookups, so there is no O(n²) work.
- **Rules are composed of evidence strategies,** so there is no if/else on what data is available. Each rule holds an ordered list of `EvidenceStrategy` objects (`Inventory…`, `Metrics…`, `BillingHeuristic…`). The first strategy that returns a verdict wins and sets the confidence.

| Rule | `high` confidence (inventory/metrics or explicit signal) | `suspected` (billing heuristic) |
|---|---|---|
| `unattached_disk` | Inventory has `attached_to` empty, or state `available`/`Unattached` | **Only for IO-metered disk types** (AWS magnetic `standard`, Azure Standard HDD/SSD), matched by `rules.unattached_disk.io_metered_usage_patterns`: storage charged on ≥ `min_active_days` with zero IO/transaction usage. Other disk types need inventory (R1). *M3 (E1): Azure ships with no pattern, because `MeterSubCategory` doesn't separate storage from transactions; see features/rule-engine.md.* |
| `idle_public_ip` | AWS `PublicIPv4:IdleAddress` (or legacy `ElasticIP:IdleAddress`) line item, or inventory `attached_to` empty | Azure public IP in a resource group with no billed VM (C4; the resource group is parsed from the ARM ID, G4) |
| `idle_vm` | Metrics `avg_cpu_pct` < `cpu_threshold_pct` over ≥ `min_period_days` while the VM is billed | Compute ≥ `min_hours_per_day` with network out ≤ `max_network_gb` |
| `old_snapshot` | Inventory `created_at` older than `max_age_days` | Billed continuously since first seen ≥ `max_age_days` |

- Every threshold lives in `config/defaults.yaml` under `rules.<rule_id>.*`, and enabled rules are listed in `rules.enabled`.
- `est_monthly_savings = avg_daily_cost × rules.days_per_month`.
- "Now" for age and idle checks is the latest `charge_period_start` in the data, overridable with `rules.reference_date` (G1).
- `evidence` holds readable facts, for example "0 disk operations in 30 days" or "$3.84/day storage".
- `RuleEngine` runs each rule in isolation: an error in one is logged and reported, and the others carry on.
- Re-running analysis upserts findings and keeps the existing status and audit history.

## 6. Remediation (`app/core/remediation/`)
- `RemediationGenerator` registry keyed by `(provider, resource_type)`: 8 thin generators (4 kinds × 2 clouds) that render **templates from `config/remediation_templates.yaml`** (a `string.Template` per step, each with a CLI and a Python SDK variant).

| Kind | AWS (snapshot first, then delete) | Azure |
|---|---|---|
| Disk | `aws ec2 create-snapshot`, then `aws ec2 delete-volume` | `az snapshot create`, then `az disk delete --ids … --yes` |
| Public IP | `aws ec2 release-address` | `az network public-ip delete --ids` |
| VM | `aws ec2 create-image`, then `stop-instances`. `terminate-instances` is emitted **commented out**, and only for `high`-confidence findings (R4b). | `az snapshot create` (OS disk), then `az vm deallocate`. `az vm delete` is emitted **commented out**, and only for `high`-confidence findings (R4b). |
| Snapshot | `aws ec2 delete-snapshot` | `az snapshot delete --ids` |

  Each kind also gets a boto3 / `azure-mgmt-compute` / `azure-mgmt-network` snippet.
- **Safety:**
  - Resource IDs are validated against regexes per kind from configuration (`vol-[0-9a-f]+`, `/subscriptions/.../providers/Microsoft.Compute/disks/...`).
  - Every argument is `shlex.quote`d. A crafted ID in a billing file cannot inject commands; it is rejected and logged as a warning.
  - Destructive steps are flagged in the output.
- **Dry-run by default:**
  - The exported `.sh` starts with `DRY_RUN="${DRY_RUN:-1}"` and runs every command through a `run()` wrapper. In dry-run mode the wrapper only echoes the command, which works for both clouds.
  - AWS EC2 commands also get `--dry-run` while dry-run is on.
  - The `.py` export uses a `DRY_RUN` flag in the same way.
- **Script export of approved findings only:** `ScriptBundleBuilder` includes only `status=approved` findings and raises `ValidationError` if there are none. The file has a header listing the findings, the total savings, the date and a warning.

## 7. Services (`app/core/services/`), one use case each
`UploadService`, `AnalysisService`, `FindingService` (filter, paginate, change status, audit), `RemediationService` (plan per finding, script export), `SummaryService` (KPIs).

## 8. API (`/api/v1`, API key in the `X-API-Key` header, from configuration)
| Method | Path | Purpose |
|---|---|---|
| POST | `/uploads` | Multipart file plus `provider` (optional, auto-detected) and `kind`. Returns an upload report. |
| GET | `/uploads`, `/uploads/{id}` | List or get uploads |
| POST | `/analysis/run` | Run the rule engine over all data and return counts per rule and confidence |
| GET | `/findings` | Filters: provider, rule_id, status, confidence, min_savings, limit, offset |
| GET | `/findings/{id}` | Finding, evidence and audit trail |
| POST | `/findings/{id}/approve`, `/findings/{id}/ignore`, `/findings/{id}/reopen` | Status change with an optional note. The actor comes from the `X-Actor` header, defaulting to `DEFAULT_ACTOR` from configuration. |
| GET | `/findings/{id}/remediation` | Plan steps, CLI and SDK |
| GET | `/remediation/script?format=sh\|py` | Download the script for approved findings only |
| GET | `/summary` | Total spend, waste, potential and approved savings, breakdown by rule, provider and region |
| GET | `/health` | Liveness check |

## 9. Dashboard (`dashboard/`)
- **Upload:** pick provider and kind, upload a file, run analysis.
- **Overview:** KPI tiles (spend, identified waste, monthly savings, approved savings) and charts by rule, provider and region.
- **Findings:** filterable table, plus a detail panel with evidence, copyable CLI/SDK blocks and Approve / Ignore / Reopen with a note.
- **Scripts:** download `.sh` or `.py` for the approved findings.

## 10. Configuration & tooling
- **Settings:** `app/config/settings.py` uses pydantic-settings, loaded from env, then `.env`, then `config/defaults.yaml`.
  - `DATABASE_URL` is supported directly, as in the spec, and other keys are nested (`RULES__IDLE_VM__CPU_THRESHOLD_PCT`).
  - `API_KEY` is a `SecretStr`.
  - Covers CORS, timeouts and retries, chunk size, upload limit, and redaction keys.
- **uv:**
  - **Not installed yet.** M1 installs it with the official Windows installer, `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`. That download needs your OK when we get there.
  - Then `uv init`, `uv add fastapi uvicorn[standard] sqlalchemy pydantic-settings structlog tenacity httpx streamlit python-multipart pyyaml pandas`, and `uv add --dev pytest pytest-cov ruff mypy bandit pip-audit`.
  - The `uv.lock` file is committed.
  - `scripts/run_api.ps1` runs `uv run uvicorn app.api.main:app` and `scripts/run_dashboard.ps1` runs `uv run streamlit run dashboard/app.py`.
- **Sample data:** `scripts/generate_samples.py` is seeded and driven by `config/sample_data.yaml`. It writes to `sample_data/`: AWS CUR and Azure cost-details billing as CSV and JSON, `describe-volumes` and `az disk list` inventory JSON, `metrics.csv` and `expected_findings.json`. **Planted waste** of known counts sits among decoys. See [features/sample-data.md](features/sample-data.md).

## 11. Documentation (kept current in each milestone)
- **Feature docs** in `doc/features/`: `ingestion.md`, `rule-engine.md`, `remediation.md`, `findings-workflow.md`, `dashboard.md`, `sample-data.md`. Each opens with its §2 assessment.
- Update `architecture.md` (new `app/` layout), `configuration.md`, `api.md`, `security.md` (injection defence, generate-only, dry-run, the IAM permissions the commands need) and `CHANGELOG.md`.
- **ADR 0002:** the input strategy (billing, plus optional inventory and metrics, with the confidence model) and generate-only remediation.
- **Update ADR 0001:** the `app/` layout and uv.
- **Root `README.md`:** quick start with uv.

## 12. Milestones (each starts with its assessment and ends with the AGENTS.md §15 checklist)
| # | Milestone | Est. |
|---|---|---|
| M1 | Install uv; scaffold `pyproject`, settings, logging, core models, Protocols and errors, db session, bootstrap, `/health` | 40m |
| M2 | Sample generator, normalizers and readers, upload service and API | 70m |
| M3 | Aggregator, evidence strategies, 4 rules, rule engine, analysis API | 55m |
| M4 | Findings workflow (approve/ignore/reopen, audit), summary API | 25m |
| M5 | Remediation templates, 8 generators, safety checks, script export | 45m |
| M6 | Streamlit dashboard | 45m |
| M7 | Tests and coverage, ruff/mypy/bandit/pip-audit, docs sweep, README | 35m |
| | **Total** | **≈ 5h 15m** (finish ≈ 6h incl. planning) |

## 13. Process
- Plan mode blocks edits, so the Turn 3 prompt and this feedback are appended to `prompts.md` first thing after approval.
- Elapsed time is reported every turn from `.timer_start`.

## 14. Verification
1. `uv run pytest --cov=app` passes, with ≥ 80% coverage on `app/core`. `uv run ruff check .`, `uv run mypy app` and `uv run bandit -r app` are clean.
2. Generate samples, start the API, then use `/docs` to upload all billing, inventory and metrics files. Auto-detection is correct and the row counts match. Re-uploading an overlapping export does not double the spend totals.
3. Run `/analysis/run`. Finding counts per rule, provider and confidence equal the planted waste exactly, with no findings on healthy resources.
4. Approve 2 findings, ignore 1, and check the audit events. `/remediation/script` contains only the 2 approved findings, snapshot first. `bash -n` and `py_compile` both pass. With no approved findings the export returns an error. A crafted ID such as `vol-1; rm -rf /` is rejected. The VM terminate/delete step is commented out, and appears only for `high` findings. Audit events show the actor.
5. Change `DATABASE_URL` to a different SQLite file and confirm the app runs on the new file (this shows the database is swappable).
6. Run the dashboard and check it in the browser pane: upload, KPIs, findings, approve/ignore and script download.
