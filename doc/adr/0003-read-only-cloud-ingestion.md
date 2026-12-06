# ADR 0003: Read-only cloud ingestion (billing sync)

| Field | Value |
|---|---|
| Status | Accepted (2026-12-06) |
| Supersedes | ADR 0002, "Rejected alternatives: live cloud API scanning", for **billing ingestion only** |

## Context
Billing exports could only be uploaded by hand. The user asked for the app to fetch them from AWS and Azure, triggered by a button on the dashboard, with the button shown only when the sync settings are present. Scheduled or background sync is explicitly not wanted.

## Decision
1. The API may make **read-only** cloud calls to fetch billing exports:
   - **AWS:** list and download CUR / Data Export CSV files (`.csv` or `.csv.gz`) from the configured S3 bucket and prefix.
   - **Azure:** request a Cost Details report (`generateCostDetailsReport`) for the configured scope, wait for it, and download its CSV blobs.
2. Fetched files go through the **existing upload path** (`UploadService.ingest`): same format detection, row checks, duplicate guard and natural-key upsert. A file already ingested is reported as `unchanged`, so a sync can be re-run safely.
3. **A source exists only when its settings are set** (`SYNC__AWS__BUCKET`, `SYNC__AZURE__SCOPE`). With neither set, there is no source, `GET /api/v1/sync/sources` returns an empty list, and the dashboard hides the sync button.
4. **Manual trigger only:** `POST /api/v1/sync`, called by the dashboard button. No scheduler, no background job.
5. **Credentials never enter our settings.** AWS uses its standard credential chain (environment, profile, instance role); Azure uses `DefaultAzureCredential` (service principal environment variables, `az login`, managed identity). Minimum permissions are read-only and listed in `security.md`.
6. Cloud SDKs (`boto3`, `azure-identity`) are an optional extra (`cloud`). A configured source without the extra stops startup with a clear message.
7. **Remediation is unchanged:** commands are generated, never executed (ADR 0002 still applies).

## Consequences
- New layer `app/providers/` (adapters implementing the core `BillingSource` Protocol), like `app/db` implements repository ports. Core stays free of SDK imports; a quality test enforces it.
- New errors `ProviderError` (502) and `ProviderTimeoutError` (504). All outbound calls have configured timeouts and tenacity retries for transient failures only.
- A sync that partly fails returns 200 with per-source and per-file outcomes; one failing source does not stop the other.
- Gzip support is added to ingestion (R11), with a decompressed-size cap.

## Rejected alternatives
- **Scheduled sync:** rejected by the user; the button is the only trigger.
- **AWS Cost Explorer `GetCostAndUsageWithResources`:** only 14 days of history (breaks `old_snapshot` from billing), must be opted into, and is charged per request.
- **Full Azure SDK (`azure-mgmt-costmanagement`):** large dependency; the REST API through `httpx2` (already used) is enough.
- **Showing the button based on the dashboard's own environment:** the API process holds the settings, so the dashboard asks the API which sources exist. One source of truth, and it works when the two run on different machines.
