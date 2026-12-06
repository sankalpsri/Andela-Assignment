# Security

- Secrets come only from env or `.env` (git-ignored) and are typed as `SecretStr`. They are never logged.
- Remediation commands change the cloud only when a user runs them: from an exported script (**dry-run by default**, `REMEDIATION__DRY_RUN_DEFAULT`) or with **Execute** on the Scripts page (ADR 0004). Both cover **approved** findings only, and approvals and executions are audited. Otherwise the app's only cloud calls are the optional, read-only billing sync (ADR 0003).
- Parameterised SQL only (ORM). `yaml.safe_load` only.
- Scans: `bandit`, `pip-audit` and `detect-secrets`, all run by `scripts/check.ps1` (and the optional pre-commit hooks). Secret findings are checked against `.secrets.baseline`, whose entries are reviewed placeholders (`user:pass` URL examples, header names, test keys); a test keeps every entry marked as reviewed.
- `tests/quality` fails the build on `eval`, `exec`, `pickle`, `yaml.load`, `print`, bare or silent `except`, and `os.environ` reads outside the settings modules.

## API
- **API key:** `SECURITY__API_KEY` (a `SecretStr`) protects every `/api/v1` route except `/health`, checked in constant time. Startup fails without a key unless `ENVIRONMENT` is in `SECURITY__ANONYMOUS_ENVIRONMENTS` (default `dev`, `test`). 401 responses never echo the key.
- **Audit trail:** each approve, ignore or reopen writes an append-only row with actor, action, note, time and the status before and after. There is no API to change or delete audit rows.
- **PII:** the actor (`X-Actor`) may be a name or an email. It is stored in the audit trail and returned by the API, but never logged; logs carry finding id, action and statuses only. The actor is validated against `HTTP__ACTOR_PATTERN` (no control characters, so no log or header injection).
- **Concurrency:** status changes use a conditional `UPDATE … WHERE status IN (allowed)`, so two reviewers cannot both move the same finding.

## Dashboard
- Talks to the API only, over HTTP, with connect and read timeouts. It holds no database credentials.
- `DASHBOARD_API_KEY` is a `SecretStr`, sent only in the API key header, never logged or shown.
- Errors show the API's problem `detail` only, never a stack trace or response body. Dashboard logs carry the HTTP status, not the body or the actor.
- Remediation scripts are offered for download and shown as text. **Execute** sends finding IDs to the API, never commands: the API regenerates the commands from its own templates.
- Uploads and status changes are not retried, so a timeout can't approve twice or upload twice (the API's 409 guards would also stop it).

## Remediation scripts (command injection)
- Resource IDs come from uploaded files, so they are untrusted. A generator only runs if the ID **fully matches** a strict pattern for its kind (e.g. `vol-[0-9a-f]{8,17}`); anything else (`vol-1; rm -rf /`, newlines, `$(...)`, quotes, a different resource kind) is rejected, logged without the raw value, and listed as skipped.
- Every substituted value is still `shlex.quote`d in CLI commands and `repr`'d in SDK calls, and regions must match a per-provider pattern.
- Text from data that appears in script comments (currency, reasons) has non-printable characters removed, so it can't end the comment line.
- Templates use `string.Template` (no expressions) and come only from the committed `config/remediation_templates.yaml`.
- Destructive steps are marked `[DESTRUCTIVE]`; snapshots/AMIs come first; VM terminate/delete is commented out and emitted only for `high` findings (R4b).

## Cloud billing sync (ADR 0003)
- **Off by default.** A source exists only when `SYNC__AWS__BUCKET` or `SYNC__AZURE__SCOPE` is set; otherwise the app makes no cloud call and needs no cloud credentials.
- **Manual only.** A sync runs when someone clicks **Sync now** (or calls `POST /api/v1/sync` with the API key). There is no schedule.
- **Credentials are not app settings.** boto3 uses the standard AWS chain (`AWS_PROFILE`, `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`, or an IAM role); azure-identity uses `DefaultAzureCredential` (`AZURE_TENANT_ID` / `AZURE_CLIENT_ID` / `AZURE_CLIENT_SECRET`, `az login`, or a managed identity). The app never stores, logs or returns them; auth failures return a generic hint.
- **Read-only.** AWS: `s3:ListBucket` (limited to the export prefix) and `s3:GetObject` on the export bucket. Azure: the **Cost Management Reader** role on the scope. Nothing else is needed.
- **SSRF guard.** The Azure status URL must be https on the management host, and report download URLs must be https on a host ending in `SYNC__AZURE__ALLOWED_BLOB_HOST_SUFFIX`; any other URL is refused. Download (SAS) URLs carry their own token, get no `Authorization` header and are never logged.
- **Bounded.** Every call has connect and read timeouts; only transient errors (timeouts, throttling, 429, 5xx) are retried, with backoff. Downloads stop past `INGESTION__MAX_UPLOAD_MB`, and gzip files are rejected if they expand past it (gzip-bomb guard). At most `SYNC__AWS__MAX_FILES` S3 files are fetched per sync.
- **Untrusted content.** Fetched files go through the same validation as uploads.

## Minimum cloud permissions
Without sync, the app needs **no** cloud credentials: it reads uploaded files only. With sync, see the read-only permissions above. The person running an exported script needs:

| Provider | Analysis (to produce the uploads) | Running the generated steps |
|---|---|---|
| AWS | Read-only: Cost and Usage Report access (`cur:DescribeReportDefinitions`, S3 `GetObject` on the CUR bucket), `ec2:DescribeVolumes` | `ec2:CreateSnapshot`, `ec2:DeleteVolume`, `ec2:ReleaseAddress`, `ec2:StopInstances`, `ec2:CreateImage`, `ec2:TerminateInstances` (only if uncommented), `ec2:DeleteSnapshot`, `ec2:CreateTags` (if tagging is added) |
| Azure | `Cost Management Reader`, `Reader` (for `az disk list`) | `Microsoft.Compute/snapshots/write`, `Microsoft.Compute/disks/delete`, `Microsoft.Network/publicIPAddresses/delete`, `Microsoft.Compute/virtualMachines/deallocate/action`, `Microsoft.Compute/virtualMachines/delete` (only if uncommented), `Microsoft.Compute/snapshots/delete` |

Scope these to the affected accounts, subscriptions or resource groups and grant them only for the cleanup window.

## Command execution (ADR 0004)
- **Where it runs:** on the API host, with that host's `aws` / `az` CLI login. Give that login only the "Running the generated steps" permissions above, scoped to the cleanup, and remove them afterwards.
- **Guards:**
  - Approved findings only, each run once.
  - Programs allow-listed (`EXECUTION__ALLOWED_PROGRAMS`); no shell (argv lists, `shell=False`); a per-command timeout (`EXECUTION__TIMEOUT_S`).
  - Commented-out steps never run.
  - A live run needs the typed confirmation phrase (`EXECUTION__CONFIRM_PHRASE`) and an actor.
  - `EXECUTION__ENABLED=false` turns execution off.
- **Injection:** command values come from resource IDs that must fully match strict patterns and are shell-quoted; the request carries only finding IDs.
- **Output:** each command's output tail (`EXECUTION__OUTPUT_MAX_CHARS`) is returned to the caller and never logged.
- **Audit:** each live run adds an `execute` / `execute_failed` entry (actor, time, summary) to the finding's audit trail.
- **Authorization:** the endpoint is behind the API key like every other route. There are no per-user roles yet: anyone with the dashboard and a name can execute. Restrict network access to the dashboard accordingly.

## Rule customization
Saved rule settings (`rule_overrides` table) are validated against the same bounds as `config/defaults.yaml` and record who changed them. Patterns and resource types cannot be changed from the API.

## Threat notes
_Add threat notes per feature._
