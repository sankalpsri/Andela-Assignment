# Configuration Reference

Sources, highest priority first:
1. Environment variables. Top-level keys use their plain name (`DATABASE_URL`). Nested keys use `__` (`LOGGING__LEVEL=DEBUG`).
2. `.env` (git-ignored; copy `.env.example`).
3. `config/defaults.yaml`, the committed documented defaults. Set `APP_CONFIG_FILE` to use another file.

Settings fields have **no defaults in code**. A missing or invalid value stops startup with a validation error. Nothing is hardcoded (see [AGENTS.md §4](../AGENTS.md#4-configuration-nothing-hardcoded)).

| Key (env name) | Type | Default | Description |
|---|---|---|---|
| `APP_CONFIG_FILE` | path | `config/defaults.yaml` | Location of the YAML defaults (environment only) |
| `APP_NAME` | str | `Cloud Cost Optimizer & Remediation Engine` | Title in OpenAPI and `/health` |
| `APP_VERSION` | str | `0.1.0` | Reported version |
| `ENVIRONMENT` | str | `dev` | Deployment environment label |
| `API_V1_PREFIX` | str | `/api/v1` | Prefix for all versioned routes |
| `DATABASE_URL` | str | `sqlite:///./data/app.db` | SQLAlchemy URL. For Postgres, set `postgresql+psycopg://user:pass@host:5432/db` and run `uv sync --extra postgres`. No code changes. Never logged. |
| `DATABASE_ECHO` | bool | `false` | Log SQL statements (debug only) |
| `DATABASE_POOL_PRE_PING` | bool | `true` | Check pooled connections before use |
| `SQLITE_JOURNAL_MODE` | `WAL`\|`DELETE`\|`TRUNCATE`\|`MEMORY` | `WAL` | SQLite journal mode (ignored on other backends) |
| `LOGGING__LEVEL` | `DEBUG`…`CRITICAL` | `INFO` | Root log level |
| `LOGGING__FORMAT` | `json`\|`console` | `json` | JSON for machines; console for local development |
| `LOGGING__REDACT_KEYS` | list[str] (JSON in env) | `password`, `secret`, `token`, `api_key`, `authorization`, `database_url`, … | Key fragments whose values are masked in every log line |
| `LOGGING__REDACTION_MASK` | str | `***` | Replacement text |
| `HTTP__CORRELATION_ID_HEADER` | str | `X-Request-ID` | Header read and echoed for request tracing |
| `HTTP__CORRELATION_ID_PATTERN` | regex | `^[A-Za-z0-9._-]{1,128}$` | Inbound IDs that don't match are replaced (prevents log injection) |
| `HTTP__ACTOR_HEADER` | str | `X-Actor` | Header naming who approves, ignores or reopens a finding (R12) |
| `HTTP__ACTOR_PATTERN` | regex | `^[A-Za-z0-9._@ -]{1,128}$` | Actors that don't match are rejected with 422 |
| `SECURITY__API_KEY` | secret \| null | `null` | API key for every `/api/v1` route except health. Set it in the environment only; never commit it |
| `SECURITY__API_KEY_HEADER` | str | `X-API-Key` | Header carrying the key |
| `SECURITY__ANONYMOUS_ENVIRONMENTS` | list[str] | `dev`, `test` | `ENVIRONMENT` values allowed to run without a key; any other environment fails at startup without one |
| `findings.transitions` | map action → `{from_statuses, to_status}` | approve: open→approved; ignore: open→ignored; reopen: approved/ignored→open | Allowed review transitions; every action must be listed |
| `SUMMARY__POTENTIAL_STATUSES` | list | `open`, `approved` | Finding statuses counted in potential monthly savings |
| `SUMMARY__APPROVED_STATUSES` | list | `approved` | Finding statuses counted in approved monthly savings |
| `INGESTION__SCHEMAS_FILE` | path | `config/ingestion_schemas.yaml` | Export-format definitions (relative paths resolve from the project root) |
| `INGESTION__MAX_UPLOAD_MB` | int > 0 | `50` | Upload size cap; larger files return 413 before parsing |
| `INGESTION__CHUNK_SIZE` | int > 0 | `500` | Rows per bulk upsert; also the streaming chunk when analysis reads stored rows |
| `INGESTION__REJECTED_SAMPLE_SIZE` | int ≥ 0 | `20` | Rejected rows (number and reason) kept in the upload report |
| `INGESTION__JSON_ENVELOPES` | list[str] | `value`, `Volumes` | Object keys that wrap the record array in JSON files |
| `PAGINATION__DEFAULT_LIMIT` | int > 0 | `50` | Page size when `limit` is omitted |
| `PAGINATION__MAX_LIMIT` | int > 0 | `200` | Largest allowed `limit` (above it: 422) |

## Remediation (`remediation.*`)
| Key (env name) | Type | Default | Description |
|---|---|---|---|
| `REMEDIATION__TEMPLATES_FILE` | path | `config/remediation_templates.yaml` | Step templates per (provider, resource type) |
| `REMEDIATION__DRY_RUN_DEFAULT` | bool | `true` | Default of the `DRY_RUN` switch in exported scripts (true = only print commands) |
| `REMEDIATION__EXPORT_PAGE_SIZE` | int > 0 | `200` | Approved findings read per query during export |
| `REMEDIATION__FILENAME_PREFIX` | str (`[A-Za-z0-9._-]`) | `cco-remediation` | Download name: `<prefix>-<UTC timestamp>.sh\|py` |

`config/remediation_templates.yaml` holds `backup_name_template` (`cco-finding-${finding_id}`), `region_patterns` per provider, and one generator per (provider, resource type): `id_pattern` (must fully match the resource ID; named groups become variables) and `steps` (`title`, `cli`, `sdk`, `destructive`, `commented`, `min_confidence`). Unknown placeholders or duplicate generators stop startup. See [features/remediation.md](features/remediation.md).

## Command execution (`execution.*`, ADR 0004)
| Key | Type | Default | Description |
|---|---|---|---|
| `EXECUTION__ENABLED` | bool | `true` | `false` refuses every run of `POST /remediation/execute` |
| `EXECUTION__CONFIRM_PHRASE` | str (1–64) | `EXECUTE` | Phrase a live run must carry (`confirm`); keep equal to `DASHBOARD_EXECUTE_CONFIRM_PHRASE` |
| `EXECUTION__ALLOWED_PROGRAMS` | set of str | `[aws, az]` | The only programs a generated command may start |
| `EXECUTION__TIMEOUT_S` | float > 0 | `300` | Timeout of each command (seconds) |
| `EXECUTION__OUTPUT_MAX_CHARS` | int > 0 | `4000` | Tail of each command's output returned to the caller (never logged) |
| `EXECUTION__MAX_FINDINGS` | int > 0 | `200` | Findings per request |

## Rules (`rules.*`)
Every rule's numeric parameters and its on/off state can be changed from the dashboard's **Rules** page (`PUT /api/v1/rules/{rule_id}`). The changes are stored in the `rule_overrides` table and applied on top of these defaults from the next analysis run; **Reset to defaults** removes them.

Patterns are Python regular expressions (`re.search`). "Per provider" values are maps keyed by `aws` / `azure`; a provider without an entry gets no opinion from that strategy. See [features/rule-engine.md](features/rule-engine.md).

| Key (env name) | Type | Default | Description |
|---|---|---|---|
| `RULES__ENABLED` | list[str] | all four rules | Rules to run, in order. Unknown ids stop startup. |
| `RULES__REFERENCE_DATE` | date \| null | `null` | "Today" for ages and windows. `null` = latest billed day in the data (G1), or the clock when there is no billing data |
| `RULES__DAYS_PER_MONTH` | int > 0 | `30` | `est_monthly_savings = avg daily cost × days_per_month` |
| `RULES__SAVINGS_WINDOW_DAYS` | int > 0 | `30` | Average daily cost is taken over billed days in this window before the reference date |
| `RULES__ACTIVE_WITHIN_DAYS` | int ≥ 0 | `3` | Billed resources with no charge in this window are treated as deleted and skipped (E3) |
| `rules.resource_group_patterns` | regex per provider | `azure: (?i)/resourcegroups/([^/]+)/` | First group = resource group (G4) |
| `rules.unattached_disk.resource_types` | list | `[disk]` | Types the rule evaluates |
| `rules.unattached_disk.unattached_states` | list[str] | `available`, `unattached` | Inventory states meaning "not attached" (case-insensitive) |
| `rules.unattached_disk.min_active_days` | int > 0 | `30` | Billing heuristic: storage billed at least this many days |
| `rules.unattached_disk.io_metered_usage_patterns` | regex list per provider | `aws: (^\|-)EBS:VolumeUsage$` | Disk types that bill IO; only these get the billing heuristic (R1, E1) |
| `rules.unattached_disk.io_usage_patterns` | regex list per provider | `aws: (^\|-)EBS:VolumeIOUsage` | IO usage types |
| `rules.idle_public_ip.resource_types` | list | `[public_ip]` | |
| `rules.idle_public_ip.unattached_states` | list[str] | `available`, `unattached`, `unassociated` | Inventory states meaning "not associated" |
| `rules.idle_public_ip.idle_usage_patterns` | regex list | `(^\|-)(PublicIPv4\|ElasticIP):IdleAddress$` | Explicit "idle address" usage (high) |
| `rules.idle_public_ip.in_use_usage_patterns` | regex list | `(^\|-)(PublicIPv4\|ElasticIP):InUseAddress$` | Explicit "in use" usage (clears) |
| `RULES__IDLE_PUBLIC_IP__MIN_IDLE_DAYS` | int > 0 | `7` | Idle usage needed on at least this many days |
| `rules.idle_public_ip.group_peer_types` | list | `[vm]` | An IP in a resource group with none of these types billed is suspected (C4) |
| `rules.idle_vm.resource_types` | list | `[vm]` | |
| `RULES__IDLE_VM__CPU_THRESHOLD_PCT` | float (0, 100] | `5.0` | Average CPU below this is idle |
| `RULES__IDLE_VM__MIN_PERIOD_DAYS` | int > 0 | `14` | Shorter metric periods give no opinion |
| `RULES__IDLE_VM__MIN_ACTIVE_DAYS` | int > 0 | `14` | Billing heuristic: compute billed at least this many days |
| `RULES__IDLE_VM__MIN_HOURS_PER_DAY` | float (0, 24] | `20` | Billing heuristic: "always on" |
| `RULES__IDLE_VM__MAX_NETWORK_GB_PER_DAY` | float ≥ 0 | `0.1` | Billing heuristic: "no traffic" |
| `rules.idle_vm.compute_usage_patterns` | regex list per provider | `aws: (^\|-)BoxUsage`, `azure: .*` | Compute-hour usage types |
| `rules.idle_vm.network_usage_patterns` | regex list per provider | `aws: (^\|-)DataTransfer-Out-Bytes$` | Outbound traffic usage types; providers without one skip the heuristic (E2) |
| `rules.old_snapshot.resource_types` | list | `[snapshot]` | |
| `RULES__OLD_SNAPSHOT__MAX_AGE_DAYS` | int > 0 | `90` | Snapshots at least this old are flagged |

## Cloud billing sync (`sync.*`, ADR 0003)
Sync runs only on demand (the dashboard's **Sync now** button or `POST /api/v1/sync`); there is no schedule. A source exists only when its key setting is set: `SYNC__AWS__BUCKET` for AWS, `SYNC__AZURE__SCOPE` for Azure. With neither, `GET /api/v1/sync/sources` returns no sources and the dashboard hides the button. Needs `uv sync --extra cloud`. Credentials are never app settings: boto3 reads `AWS_PROFILE` / `AWS_ACCESS_KEY_ID` + `AWS_SECRET_ACCESS_KEY` / an IAM role, and azure-identity reads `AZURE_TENANT_ID` + `AZURE_CLIENT_ID` + `AZURE_CLIENT_SECRET` / `az login` / a managed identity. See [security.md](security.md) for the minimum permissions.

| Key (env name) | Type | Default | Description |
|---|---|---|---|
| `SYNC__LOOKBACK_DAYS` | int > 0 | `35` | Days back from today fetched when the request gives no `lookback_days` |
| `SYNC__MAX_LOOKBACK_DAYS` | int > 0 | `400` | Largest `lookback_days` a request may ask for (above it: 422); `lookback_days` must not exceed it |
| `SYNC__TIMEOUT__CONNECT_S` | float > 0 | `5` | Connect timeout for S3 and Azure calls (seconds) |
| `SYNC__TIMEOUT__READ_S` | float > 0 | `60` | Read timeout for S3 and Azure calls (seconds) |
| `SYNC__RETRY__MAX_ATTEMPTS` | int 1–10 | `4` | Attempts for transient failures (timeouts, throttling, 429, 5xx); access errors are never retried |
| `SYNC__RETRY__BACKOFF_BASE_S` | float > 0 | `1` | Exponential backoff multiplier, also the jitter |
| `SYNC__RETRY__BACKOFF_MAX_S` | float > 0 | `20` | Longest wait between attempts |
| `SYNC__AWS__BUCKET` | S3 bucket name \| null | `null` | Bucket holding the CUR / Data Export files. Setting it turns the AWS source on |
| `SYNC__AWS__PREFIX` | str | `""` | Key prefix of the export (e.g. `cur/my-report/`) |
| `SYNC__AWS__REGION` | AWS region \| null | `null` | Bucket region; `null` = the AWS default chain |
| `SYNC__AWS__KEY_PATTERN` | regex | `\.csv(\.gz)?$` | Keys to fetch (manifests and Parquet are skipped) |
| `SYNC__AWS__MAX_FILES` | int 1–1000 | `20` | Newest matching files fetched per sync |
| `SYNC__AZURE__SCOPE` | `/subscriptions/…` or `/providers/Microsoft.Billing/…` \| null | `null` | Cost Details scope. Setting it turns the Azure source on |
| `SYNC__AZURE__MANAGEMENT_URL` | https URL | `https://management.azure.com` | Azure Resource Manager endpoint (sovereign clouds differ) |
| `SYNC__AZURE__API_VERSION` | `YYYY-MM-DD[-preview]` | `2023-11-01` | Cost Details API version |
| `SYNC__AZURE__METRIC` | `ActualCost` \| `AmortizedCost` | `ActualCost` | Cost metric of the report |
| `SYNC__AZURE__POLL_INTERVAL_S` | float > 0 | `5` | Wait between report status checks |
| `SYNC__AZURE__POLL_TIMEOUT_S` | float > 0 | `300` | Give up (504) when the report is not ready by then |
| `SYNC__AZURE__ALLOWED_BLOB_HOST_SUFFIX` | `.host.suffix` | `.blob.core.windows.net` | Report download URLs must be https on a host with this suffix (SSRF guard) |

## Export formats (`config/ingestion_schemas.yaml`)
Each schema describes one export format as data: `kind`, `provider` (or `provider_field` for mixed files), a `signature` of fields that must be present, field paths (dotted, with list indices; a list of candidates is tried in order), `date_formats` (`iso` or strptime patterns), `include_only` / `skip_if_missing` filters, `constants`, `tag_prefix` / `tags_json_field` and `default_currency`.
`id_case` sets ID canonicalization per provider (`azure: lower`), and `resource_type_rules` are ordered regexes over `resource_id` and `usage_type`.
Adding an export version means adding a schema here, with no code change. See [features/ingestion.md](features/ingestion.md).

## Dashboard (`config/dashboard.yaml`)
The dashboard has its own settings, because it is a separate process that only talks to the API. Priority: `DASHBOARD_*` environment variables (nested keys with `__`), then `.env`, then `config/dashboard.yaml`. `DASHBOARD_CONFIG_FILE` points to another YAML file. Invalid values stop the dashboard at startup.

| Key (env name) | Type | Default | Description |
|---|---|---|---|
| `DASHBOARD_TITLE` | str | `Cloud Cost Optimizer` | Browser and sidebar title |
| `DASHBOARD_API_BASE_URL` | URL (`http(s)://host[:port]`) | `http://127.0.0.1:8000` | Where the API runs |
| `DASHBOARD_API_PREFIX` | path | `/api/v1` | API version prefix |
| `DASHBOARD_API_KEY` | SecretStr or null | `null` | Sent as the API key header; must match `SECURITY__API_KEY` when the API requires one. Never logged or shown |
| `DASHBOARD_API_KEY_HEADER` | str | `X-API-Key` | Must match `SECURITY__API_KEY_HEADER` |
| `DASHBOARD_ACTOR_HEADER` | str | `X-Actor` | Must match `HTTP__ACTOR_HEADER` |
| `DASHBOARD_ACTOR` | str (`[A-Za-z0-9._@ -]{1,128}`) \| null | `null` | Pre-fills "Acting as" in the sidebar. With `null`, each reviewer types their name, and the review buttons stay disabled until they do (the name goes into the audit trail) |
| `DASHBOARD_PAGE_SIZE` | int 1–200 | `25` | Findings per page |
| `DASHBOARD_MAX_UPLOAD_MB` | int > 0 | `50` | Per-file limit in the upload widget; keep it equal to the API's `INGESTION__MAX_UPLOAD_MB` so oversized files are refused before uploading |
| `DASHBOARD_RESOURCE_ID_DISPLAY_LEN` | int 8–1024 | `32` | Longer resource IDs are shortened in the findings table (last path segment, `…` prefix); the details show the full ID |
| `DASHBOARD_EXECUTE_CONFIRM_PHRASE` | str (1–64) | `EXECUTE` | Phrase typed to confirm a live run on the Scripts page; keep equal to the API's `EXECUTION__CONFIRM_PHRASE` |
| `DASHBOARD_EXECUTE_DRY_RUN_DEFAULT` | bool | `true` | The Scripts page's **Dry run** box starts ticked |
| `DASHBOARD_TIMEOUT__EXECUTE_READ_S` | float > 0 | `3600` | Read timeout of **Execute** (each command may take up to `EXECUTION__TIMEOUT_S` on the API) |
| `labels.params` | map parameter → name | `cpu_threshold_pct: CPU threshold (%)`, … | Names of rule parameters on the Rules page (`DASHBOARD_LABELS__PARAMS`) |
| `DASHBOARD_DAYS_PER_MONTH` | int 1–31 | `30` | Turns the billing period's spend into a monthly average for the Overview headline ("N% of average monthly spend"). Keep it equal to the API's `RULES__DAYS_PER_MONTH` |
| `DASHBOARD_RECENT_UPLOADS` | int 1–200 | `10` | Uploads listed under **Recent uploads** |
| `DASHBOARD_ANALYSE_AFTER_IMPORT` | bool | `true` | Default of the "Run the analysis after importing" checkbox |
| `labels.formats` | map format → name | `aws_cur_legacy: AWS Cost and Usage Report (legacy)`, … | Names of the detected export formats in the import table (`DASHBOARD_LABELS__FORMATS`) |
| `labels.rules` | map rule id → name | `idle_vm: Idle VM`, … | Display names of rules (filter, table, charts). Rules missing here are shown humanized (`new_rule` → `New rule`) and are not in the Rule filter |
| `labels.providers` | map → name | `aws: AWS`, `azure: Azure` | Display names of providers |
| `labels.resource_types` | map → name | `vm: VM`, `public_ip: Public IP`, … | Display names of resource types |
| `badge_colors.status` | map status → theme color | `open: orange`, `approved: green`, `ignored: gray` | Badge colors in the findings table (`red`, `orange`, `yellow`, `green`, `blue`, `violet`, `gray`) |
| `badge_colors.confidence` | map confidence → theme color | `high: blue`, `suspected: violet` | Badge colors in the findings table |
| `DASHBOARD_LOGGING__LEVEL` | `DEBUG`…`CRITICAL` | `INFO` | Dashboard log level (logs go to stderr through the `dashboard` logger) |
| `DASHBOARD_LOGGING__FORMAT` | `console` \| `json` | `console` | Pretty console lines or one JSON object per line |
| `DASHBOARD_TIMEOUT__CONNECT_S` | float > 0 | `3` | Connect timeout (seconds) |
| `DASHBOARD_TIMEOUT__READ_S` | float > 0 | `60` | Read timeout (seconds); uploads and analysis can take a few seconds |
| `DASHBOARD_TIMEOUT__SYNC_READ_S` | float > 0 | `600` | Read timeout for **Sync now** (a cloud sync can take minutes while Azure prepares its report) |
| `DASHBOARD_RETRY__MAX_ATTEMPTS` | int 1–10 | `3` | Attempts for idempotent calls (GETs, run analysis). Uploads and status changes are never retried |
| `DASHBOARD_RETRY__BACKOFF_BASE_S` | float > 0 | `0.5` | Exponential backoff multiplier, also the jitter |
| `DASHBOARD_RETRY__BACKOFF_MAX_S` | float > 0 | `5` | Longest wait between attempts |

### Streamlit (`.streamlit/config.toml`)
Read by Streamlit itself when the dashboard is started from the project root.
| Key | Value | Why |
|---|---|---|
| `client.toolbarMode` | `viewer` | Hides Deploy and the developer menu |
| `browser.gatherUsageStats` | `false` | No usage telemetry is sent |

## Dependencies
`pyproject.toml` and `uv.lock` (managed with uv) are the source of truth. The pinned `requirements*.txt` files are generated, not hand-edited:
```
python -m uv export --format requirements-txt --no-hashes --no-dev --no-emit-project -o requirements.txt
python -m uv export --format requirements-txt --no-hashes --no-emit-project -o requirements-dev.txt
```

## Sample data generator
Configured separately in `config/sample_data.yaml`. See [features/sample-data.md](features/sample-data.md).
