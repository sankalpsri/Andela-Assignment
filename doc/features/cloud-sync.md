# Feature: Cloud Billing Sync (M8)

| Field | Value |
|---|---|
| Status | Done (M8) |
| Owner | Claude (Lead Architect session) |
| Last updated | 2026-12-06 |

## 1. Pre-Implementation Assessment (AGENTS.md §2)
1. **Problem & scope:** fetch billing exports from AWS (S3 CUR / Data Export files) and Azure (Cost Details API) when a user clicks **Sync now** on the dashboard, and ingest them like uploads. The button is shown only when the relevant settings are present. **Out of scope:** scheduled or background sync (user decision), fetching inventory or metrics, Parquet files, Cost Explorer.
2. **Acceptance criteria:**
   - With no `SYNC__AWS__BUCKET` and no `SYNC__AZURE__SCOPE`, `GET /api/v1/sync/sources` returns no sources, the dashboard shows no sync section, and `POST /api/v1/sync` returns 422.
   - With a source configured, the dashboard shows **Sync now**; clicking it calls `POST /api/v1/sync` and shows one row per fetched file (`ingested`, `unchanged` or `failed`).
   - Fetched files go through `UploadService.ingest`; re-syncing the same files reports `unchanged` and adds no rows.
   - A failing source (auth, network, timeout) is reported and the other source still syncs; a bad file is `failed` and the other files continue.
   - Every cloud call has connect/read timeouts and retries only transient failures (timeouts, throttling, 429, 5xx) with backoff and jitter; each retry is logged at WARNING.
   - `.gz` files are accepted (sync and upload) with a decompressed-size cap.
   - No real cloud calls in tests.
3. **Architecture fit:** `app/core/sync/` (models, `BillingSource` and `Ingestor` Protocols, `SyncService`), `app/providers/` (`resilience`, `aws_s3_cur`, `azure_cost_details`), `GzipReader` in `app/core/ingestion/readers.py`, `SyncSettings` in `app/config/settings.py`, wiring in `app/bootstrap.py`, `app/api/routes/sync.py`, `app/schemas/sync.py`, dashboard client and Upload page. **ADR 0003** (architecture change).
4. **Interfaces:**
   - `BillingSource.name`, `.provider`, `.fetch(window) -> Iterator[FetchedFile]` (raises `ProviderError`), `.close()`.
   - `SyncService.sources() -> list[SourceInfo]`, `.run(source_names, lookback_days) -> SyncReport`, `.close()`.
   - `GET /api/v1/sync/sources` → `{sources: [{name, provider}]}`; `POST /api/v1/sync` with optional `{sources, lookback_days}` → `{window: {start, end}, sources: [{source, provider, error, files: [{name, status, accepted_rows, error}]}]}`. New endpoints only.
5. **Configuration:** `sync.lookback_days`, `sync.max_lookback_days`, `sync.timeout.*`, `sync.retry.*`, `sync.aws.{bucket, prefix, region, key_pattern, max_files}`, `sync.azure.{scope, management_url, api_version, metric, poll_interval_s, poll_timeout_s, allowed_blob_host_suffix}`. Setting `bucket` / `scope` is what turns a source on.
6. **Data:** no schema change; synced files are stored as uploads.
7. **Failure modes:**

   | Failure | Handling |
   |---|---|
   | No source configured | `ValidationError` → 422; dashboard hides the button |
   | Unknown source name, lookback outside 1..`max_lookback_days` | `ValidationError` → 422 |
   | Credentials missing or denied (AWS `AccessDenied`, `NoCredentialsError`; Azure auth failure, 401/403) | `ProviderError`, not retried; reported on that source; other sources continue |
   | Timeout | Retried; then `ProviderTimeoutError`, reported on the source |
   | Throttling, 429, 5xx, connection error | Retried with backoff and jitter; then `ProviderError` on the source |
   | Azure report still running after `poll_timeout_s` | `ProviderTimeoutError` on the source |
   | Azure report `Failed`; manifest blob on an unexpected host (SSRF) | `ProviderError` on the source |
   | File already ingested | `unchanged` |
   | File too large, malformed, unknown format | `failed` with the reason; other files continue |
   | `cloud` extra missing while a source is configured | `ConfigurationError` at startup |
8. **Security:** read-only permissions only; credentials come from the SDKs' standard chains and are never stored, logged or returned. SAS download URLs are never logged (only counts). Blob URLs must be `https` on `allowed_blob_host_suffix`; the poll URL must be on `management_url`'s host. Downloads are capped at `ingestion.max_upload_mb` (compressed and decompressed). The endpoint is behind the API key.
9. **Performance:** O(files × rows); S3 listing is paginated and limited to `max_files` newest objects in the window; each download is bounded in memory by the size cap.
10. **Test plan:** unit (gzip reader, settings, AWS source with a fake S3 client and real botocore exceptions, Azure source with `httpx2.MockTransport` and a fake credential, `SyncService` with fake sources), integration (fake sources serving gzipped samples through the real `UploadService`; re-sync `unchanged`; analysis finds the billing findings), API (sources, run, 422s, 502/504 mapping, real wiring with a configured bucket), dashboard (client, contract, AppTest hidden/visible/click), quality (layer rules for `app/providers`).
11. **Risks & alternatives:** see ADR 0003. Risk: Azure Cost Details reports are limited to about a month per request and are throttled; `lookback_days` default 35 keeps one request per sync.
12. **Docs impact:** ADR 0003, this file, `architecture.md`, `configuration.md`, `api.md`, `security.md`, `risks.md` (R11), `README.md`, `doc/README.md`, `CHANGELOG.md`, `.env.example`.

## 2. Design
```
Dashboard "Sync now" ─► POST /api/v1/sync ─► SyncService.run(sources?, lookback?)
    window = [today − lookback_days, today]           (clock)
    for each configured BillingSource:                (errors isolated per source)
        for FetchedFile in source.fetch(window):      (app/providers, retries + timeouts)
            UploadService.ingest(...)                 ingested | unchanged (409) | failed
```
- **AWS (`aws_s3_cur`):** `ListObjectsV2` (paginated) under `prefix`; keep keys matching `key_pattern` modified within the window; newest first, at most `max_files`; `GetObject` each, read at most the size cap.
- **Azure (`azure_cost_details`):** `POST {scope}/providers/Microsoft.CostManagement/generateCostDetailsReport` → 202 + `Location`; poll every `poll_interval_s` up to `poll_timeout_s`; on `Completed` download each `manifest.blobs[].blobLink`; `NoDataFound` gives no files.
- **Button visibility:** the dashboard calls `GET /sync/sources`; an empty list (or an unreachable API) hides the section.

## 3. Configuration
See [configuration.md](../configuration.md) (`sync.*`) and [security.md](../security.md) for credentials and permissions.

## 4. Tests
See §1.10.

## 5. Change History
| Date | Change |
|---|---|
| 2026-12-06 | Initial cloud billing sync (M8). |
| 2026-12-06 | Dashboard: sync calls moved from `ApiClient` into their own `SyncClient` (and `SyncApi` Protocol on `PageContext.sync`), sharing one connection pool, so `ApiClient` stays within the AGENTS §3.2 limit of 10 public methods. `.env.example` lists every `SYNC__*` key and the SDK credential variables (commented). |
| 2026-12-06 | M8 completed. Fixes found by the new tests: the Azure report request now sends `api-version` (`SYNC__AZURE__API_VERSION` was unused); boto3 SDK retries are really off (`total_max_attempts: 1`; `max_attempts: 1` still allowed one SDK retry); an invalid `SYNC__AWS__KEY_PATTERN` now fails startup with a settings error instead of a raw regex error. Tests: gzip reader, sync service, AWS and Azure sources, wiring and settings, integration, API, dashboard page; layer rules for `app/providers`. Docs: architecture, security, README, risks (R11 resolved), ADR 0002 amended. |
