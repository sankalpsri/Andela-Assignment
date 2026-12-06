# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]
### Added
- Project scaffold: uv (`pyproject.toml`, `uv.lock`), pinned `requirements.txt` / `requirements-dev.txt`, `.gitignore`, `.env.example`, README stub.
- FastAPI app factory with `GET /api/v1/health`; typed settings (`app/config/settings.py`); pytest test for health.
- `ARCHITECTURE.md` (verbatim brief), `doc/risks.md` (risk register), `scripts/elapsed.py`.
- Data model (SQLAlchemy 2) in `app/db/`: `uploads`, `line_items`, `inventory`, `metrics`, `findings`, `audit_events`. Enums for provider, kind, confidence and status. Exact `Decimal` money and UTC-aware datetimes. Tables created on startup.
- Pydantic `Create`/`Read` schemas for every table in `app/schemas/`. New settings `DATABASE_ECHO`, `DATABASE_POOL_PRE_PING`, `SQLITE_JOURNAL_MODE`. Optional `postgres` extra (psycopg).
- Sample data generator (`scripts/generate_samples.py`, `config/sample_data.yaml`). It writes `sample_data/` with 13 planted findings, 15 decoys and `expected_findings.json`. Seeded and byte-reproducible.
- M1 completed:
  - structlog JSON logging with correlation IDs (`X-Request-ID`), request logging and redaction of secrets.
  - RFC 7807 error handlers driven by an exception→status map.
  - Core `Protocol` interfaces (`Clock`, `RecordReader`, `Normalizer`) and normalized records.
  - `app/bootstrap.py` composition root.
  - `config/defaults.yaml` as the settings source (no defaults in code).
- Dev tooling configured in `pyproject.toml`: ruff, mypy (strict), pytest-cov, bandit, pip-audit.
- ADR 0002 (inputs, confidence model, generate-only remediation).
- Sample data: extra billing columns (AWS usage amount, currency, line-item type and monthly Tax lines; Azure meter sub-category, quantity, billing currency), plus `aws_billing.json` and `azure_billing.json` (Usage Details API shape).
- Ingestion (M2): `POST /api/v1/uploads`, `GET /api/v1/uploads`, `GET /api/v1/uploads/{id}`. CSV/JSON readers, one config-driven normalizer for 7 export formats (`config/ingestion_schemas.yaml`) with auto-detection, resource-type classification, Azure ID lower-casing, row skip and reject reporting, SHA-256 duplicate guard and bulk upsert on natural keys (R6). New settings `INGESTION__*` and `PAGINATION__*`. `PayloadTooLargeError` (413).
- Rule engine (M3): `POST /api/v1/analysis/run`. `UsageAggregator` (per-resource profiles, G1 reference date, G4 resource groups), 8 evidence strategies, the rules `unattached_disk`, `idle_public_ip`, `idle_vm` and `old_snapshot` composed in a rule catalog, `RuleEngine` with per-resource failure isolation, `AnalysisService` with findings upsert that keeps status. New settings `rules.*`. The samples produce exactly the 13 expected findings.
- Findings workflow and summary (M4): `GET /api/v1/findings` (filters, paging), `GET /api/v1/findings/{id}` (with audit trail), `POST /api/v1/findings/{id}/{approve|ignore|reopen}` driven by `findings.transitions`, `GET /api/v1/summary` (spend and savings per currency, breakdowns by rule, provider and region). Actor from `X-Actor` (R12). Optional API key (`SECURITY__API_KEY`, required outside `dev`/`test`), 401 via `AuthenticationError`.
- Remediation (M5): `GET /api/v1/findings/{id}/remediation` and `GET /api/v1/remediation/script?format=sh|py`. 8 generators (AWS and Azure × disk, public IP, VM, snapshot) built from `config/remediation_templates.yaml`; snapshot/AMI first; VM terminate/delete commented out and high-confidence only (R4b); strict resource-ID patterns plus quoting against command injection; approved findings only; dry-run by default. New settings `remediation.*`, `RemediationError` (422). Minimum IAM permissions in `security.md`.
- Dashboard (M6): Streamlit app in `dashboard/` with Overview, Upload, Findings and Scripts pages; API-only `ApiClient` (httpx2, timeouts, tenacity retries with backoff and jitter for idempotent calls, friendly `ApiError`); own settings `config/dashboard.yaml` (`DASHBOARD_*`); `scripts/run_dashboard.ps1`. Dependencies: `streamlit`, `tenacity`, and `httpx2` moved from dev to runtime.
- Quality gates (M7): `scripts/check.ps1` runs ruff (lint and format), mypy strict on `app`, `scripts`, `dashboard` and `tests`, bandit, pip-audit, detect-secrets (`scripts/scan_secrets.py`, reviewed `.secrets.baseline`) and pytest with coverage (`fail_under = 95` over `app`, `dashboard`, `scripts`). Optional `.pre-commit-config.yaml`. New `tests/quality/` checks AGENTS.md rules (layers, size and nesting limits, banned calls, environment access) and docs consistency (settings documented, `.env.example`, links, feature index, API routes, run scripts). Ruff now enforces docstrings (`D`, Google) and no `print` (`T20`). Dashboard logging (`DASHBOARD_LOGGING__LEVEL`, `DASHBOARD_LOGGING__FORMAT`). Dev dependency `detect-secrets`.
- M8: manual cloud billing sync. `GET /api/v1/sync/sources` and `POST /api/v1/sync`, an AWS S3 CUR/Data Export source and an Azure Cost Details source (read-only, ADR 0003), `.csv.gz`/`.json.gz` uploads, and a dashboard **Sync now** button shown only when `SYNC__AWS__BUCKET` or `SYNC__AZURE__SCOPE` is set. No scheduled or background sync. `.env.example` lists every `SYNC__*` key plus the AWS/Azure SDK credential variables (commented). Dashboard sync calls live in a separate `SyncClient`. Layer rules for `app/providers`; docs for architecture, security, README; R11 (`.gz`) resolved.

- Rules page: turn rules on or off and change their numeric thresholds from the dashboard. New `GET/PUT/DELETE /api/v1/rules`, `rule_overrides` table, `RuleSettingsService`; the analysis builds its rule engine from the saved settings on every run. Dashboard `labels.params`.
- Execute approved remediation (ADR 0004, supersedes generate-only): `POST /api/v1/remediation/execute` runs the generated CLI commands of approved findings on the API host. Dry run lists them; a live run needs the `EXECUTION__CONFIRM_PHRASE`. Allow-listed programs, no shell, per-command timeout, once per finding, audited (`execute` / `execute_failed`). New `execution.*` settings, `DASHBOARD_EXECUTE_*`, `DASHBOARD_TIMEOUT__EXECUTE_READ_S`. The Scripts page lists every approved finding with row selection and an Execute section. AGENTS.md §16 updated.
- Dashboard UX revision (review items 12–23): Overview savings headline with approved progress, sorted and labelled Altair charts (click a rule or provider bar to open Findings filtered), next-step prompt; Upload page with one **Import files** button, per-file format detection (upload `kind` is now optional in the API), import results table, analysis after import (`DASHBOARD_ANALYSE_AFTER_IMPORT`) and recent uploads (`DASHBOARD_RECENT_UPLOADS`); sync section always shown with setup steps; Scripts page lists what is exported, labels formats, downloads in one click; `st.navigation` with one URL per page and counts; `.streamlit/config.toml` hides Deploy; "API connected" badge; `DASHBOARD_DAYS_PER_MONTH`, `labels.formats`. Evidence money is shown to the cent.
- Dashboard UX revision (review items 1–11): upload limit from `DASHBOARD_MAX_UPLOAD_MB`; only allowed actions shown (new `allowed_actions` on findings in the API); review buttons need an "Acting as" name (`DASHBOARD_ACTOR` now defaults to empty); readable labels, dates and step titles (`labels.*`); findings table with decision columns first and status/confidence badges (`badge_colors.*`); click-to-select rows, bulk approve/ignore/reopen; rule dropdown, filter chips, Clear filters; Previous/Next paging; summary card with collapsed remediation and audit sections.
### Fixed
- Azure Cost Details request now sends `api-version`; boto3 SDK retries fully disabled (`total_max_attempts: 1`) so only tenacity retries; an invalid `SYNC__AWS__KEY_PATTERN` fails startup with a clear settings error.
- Broken link to AGENTS.md in `doc/PROJECT_PLAN.md`.
- The shell-script test fed the script to bash in text mode, so on Windows it arrived with CRLF line endings and failed under WSL bash (the `bash` PowerShell finds first). It now sends bytes. The generated script itself was always LF.
- bandit `nosec` comments with an inline reason are written `# nosec BXXX  # reason`, so bandit no longer reads the reason as test IDs.
- `doc/risks.md` overstated R8, R9, R10 and R11; they now match the code (§C).
### Changed
- M7 refactors with no behaviour change: `scripts/elapsed.py` (pure `format_elapsed`), `dashboard/views/upload.py` (`upload_files`), `_describe_volume` moved out of `AwsScenarioBuilder` (class back under 200 lines; samples byte-identical).
- Remediation deviations from PROJECT_PLAN §6 (see `doc/features/remediation.md` X1–X3): dry-run prints commands instead of adding AWS `--dry-run`; no Azure OS-disk snapshot step (`az vm delete` keeps disks); no backup step for public IPs.
- Schema (M4): `findings.currency` (R10) and `audit_events.from_status` / `to_status` (before/after). There are no migrations yet: delete an existing `data/app.db` to recreate it.
- `Container` groups the use-case services in `Services`; `Page` moved to `app/core/paging.py`.
- `UnitOfWork` and `SqlUnitOfWork` are generic over their repositories; the bulk upsert moved to `app/db/upsert.py` and is shared by ingestion and findings.
- Rule-engine deviations from PROJECT_PLAN §5 (see `doc/features/rule-engine.md` E1–E4): no Azure IO-metered disk patterns by default, the VM billing heuristic only runs where a network usage pattern is configured, and resources no longer billed are skipped.
- `uploads.provider` is optional for mixed-provider inventory and metrics files. It is still required for billing (C2).
- AGENTS.md, architecture.md, configuration.md, PROJECT_PLAN.md and ADR 0001 aligned with the approved `app/` layout, a bare `DATABASE_URL` and the milestone-review decisions.
- `.gitattributes` forces LF line endings (CRLF only for Windows scripts), so committed sample files match the generator's output byte for byte on every OS.
- Plan revised with the approved risks R1 (disk heuristic only for IO-metered types), R4b (VM terminate/delete step commented out, high confidence only), R6 (line-item upsert on a natural key) and R12 (`actor` on audit events).
- `.timer_start` re-based to the first user message timestamp (2026-12-05T18:54:15.843Z).
- `AGENTS.md` engineering standards and agent operating rules.
- `doc/` structure: index, architecture, configuration, API, security, feature template, ADR 0001.
- `prompts.md` audit log and `.timer_start`.
- `doc/PROJECT_PLAN.md`: approved MVP plan (uv, FastAPI, SQLite, Streamlit; 4 rules; generate-only remediation).
