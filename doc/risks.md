# Risk & Ambiguity Register

These risks and ambiguities come from reviewing [PROJECT_PLAN.md](PROJECT_PLAN.md) and [../ARCHITECTURE.md](../ARCHITECTURE.md).
**Proposals are not applied to the design until the user approves them.** The Status column records that decision.

| Status values | Meaning |
|---|---|
| Resolved | Applied with no design change, or an interpretation the user has been told about |
| Proposed | A design change that is waiting for the user's OK |
| Approved | A proposal the user approved; it is now part of the plan (see PROJECT_PLAN.md) |
| Accepted | A known limitation that is documented and not fixed in the MVP |

## A. Ambiguities in the instructions
| ID | Ambiguity | Resolution | Status |
|---|---|---|---|
| A1 | The prompt says `docs/project_plan.md`, but the repo has `doc/PROJECT_PLAN.md`, and AGENTS.md §13 mandates `doc/`. | Keep `doc/`, because renaming would break AGENTS.md. It can be renamed on request. | Resolved |
| A2 | "Save the brief verbatim as ARCHITECTURE.md": it isn't stated which text is the brief. | Saved both the Turn 3 project brief and the requirements/architecture/data-model text from the plan feedback, word for word, under one comment header. | Resolved |
| A3 | "Folder structure from section 3" refers to §3 of the brief, which lists `app/api`, `app/core`, `app/db`, `app/schemas`, `dashboard/`, `tests/`. | Created exactly those folders, plus `app/config/` (from the approved plan, to hold settings), `data/` (the SQLite location from `DATABASE_URL`) and `scripts/`. | Resolved |
| A4 | "requirements.txt (pinned)" conflicts with the earlier decision to use uv. | uv stays the manager: `pyproject.toml` and `uv.lock` are the source of truth. `requirements.txt` and `requirements-dev.txt` are **generated** from the lock with `uv export`, so plain-pip users still get exact pins. | Resolved |
| A5 | uv was not installed, and the plan proposed the `irm … \| iex` installer. | Installed uv from PyPI instead (`python -m pip install --user uv`). That needs no admin rights and is easy to remove. Use it as `python -m uv …`. | Resolved |
| A6 | The plan's API table has `/health` at the root; this task says `/api/v1/health`. | Use `/api/v1/health`. The prefix is configuration (`API_V1_PREFIX`). | Resolved |
| A7 | Elapsed time must be measured from the user's first message, but `.timer_start` was originally set from the first tool call (18:54:24Z). | Re-based it to the first message timestamp read from the session transcript, **2026-12-05T18:54:15.843Z** (9s earlier). `scripts/elapsed.py` computes elapsed time from it. | Resolved |
| A8 | The plan has `config/defaults.yaml`, but the scaffold only needs a few settings. | The scaffold puts defaults in the pydantic `Settings` fields (still configuration, overridable by env or `.env`). The YAML layer arrives with the rule thresholds in M3. | Resolved |

## B. Technical risks in the plan
| ID | Risk | Proposed resolution | Status |
|---|---|---|---|
| R1 | **AWS gp2/gp3/io1/io2 volumes have no per-request IO charges**, and only magnetic `standard` volumes bill `EBS:VolumeIOUsage`. The same goes for Azure Premium SSD, which has no transaction meter. So the billing-only "zero IO ⇒ unattached" heuristic gives **false positives** for most modern disks. | Apply the billing heuristic only to IO-metered disk types (AWS `standard`, Azure Standard HDD/SSD), set in config as `rules.unattached_disk.io_metered_usage_patterns`. For other disk types, report `unattached_disk` only when inventory shows the disk unattached. Document a coverage matrix. | **Approved** (2026-12-05) |
| R2 | AWS renamed the idle-IP usage type in 2024 (`ElasticIP:IdleAddress` → `PublicIPv4:IdleAddress`). | Classification patterns match both names, from config. | Resolved |
| R3 | Azure public IPs are billed whether or not they are attached, and bandwidth is metered on the VM/NIC, not on the IP. So billing alone can't tell that an Azure IP is idle. | Azure `idle_public_ip` from billing alone stays `suspected` with that caveat in its evidence. `high` requires inventory. | Accepted |
| R4 | Idle-VM billing heuristic: intra-AZ traffic is free and so not billed, which means zero data-transfer cost doesn't prove a VM is idle. | Billing-only VM findings stay `suspected`. | Resolved |
| R4b | (R4 continued) Terminating an idle VM is irreversible. | The generated VM script stops or deallocates by default. The terminate/delete step is emitted **commented out**, and only for `high`-confidence findings. | **Approved** (2026-12-05) |
| R5 | `old_snapshot` from billing alone can't be older than the export window: a 30-day export never shows a 90-day-old snapshot. | First-seen is computed across **all** uploads, so history builds up. Without inventory, the rule needs at least `max_age_days` of export history, and the docs say so. | Resolved |
| R6 | Re-exported or month-to-date CUR files overlap but have different hashes, so line items get double counted. | Upsert line items on a natural key `(provider, resource_id, usage_type, charge_period_start)` so the latest upload wins. The file-hash guard stays for exact duplicates. | **Approved** (2026-12-05) |
| R7 | CUR includes `lineItem/ResourceId` only if "include resource IDs" was enabled. Tax, credit, refund and RI-fee rows have no resource. | Rows without a resource ID, and line-item types outside a configured allow-list (`Usage`, `DiscountedUsage`, `SavingsPlanCoveredUsage`), are skipped and counted in the upload report. | Resolved |
| R8 | Savings-plan and RI-covered usage shows unblended cost of about 0, which **understates savings**. Azure Actual and Amortized exports differ the same way. | The cost column priority is configured per schema (e.g. `lineItem/UnblendedCost`, falling back to `pricing/publicOnDemandCost` when covered). The column used is recorded in the evidence. | Accepted (M7) |
| R9 | Billing granularity: monthly-granularity CUR breaks the "active days" and "hours per day" metrics. | Reject monthly-granularity files with a clear `ValidationError`. Hourly and daily are supported. | Accepted (M7) |
| R10 | Mixed currencies across uploads would make KPI sums meaningless. | KPIs are grouped per currency. The dashboard shows the main currency and warns when there is more than one. | Resolved |
| R11 | Real exports can be GBs, gzip-compressed or Parquet. | Streamed CSV/JSON plus `.gz` up to `INGESTION__MAX_UPLOAD_MB`. Parquet is out of MVP scope and documented. | Accepted |
| R12 | `audit_events` has no `actor`, so it's unknown *who* approved a destructive script. | Add an `actor` column, filled from an `X-Actor` header (the dashboard sends the configured user name). This is a data-model change. | **Approved** (2026-12-05) |
| R13 | ~~Superseded 2026-12-05 by the Turn 7 spec: inventory is native `describe-volumes` / `az disk list` JSON (see milestone-review.md C1).~~ The inventory and metrics upload format is our own CSV/JSON schema, while real teams have AWS Config or `describe-volumes` / `az disk list` output. | The MVP accepts the documented generic schema. Native-format adapters can be added later as new `Normalizer` classes without other code changes. | Accepted |
| R14 | SQLite write locking with uvicorn workers plus Streamlit. | Run a single uvicorn worker and enable WAL mode through an engine event. Postgres via `DATABASE_URL` for scale. | Resolved |
| R15 | Remediation commands are built from untrusted file content, so command injection is possible. | Validate IDs against regexes per kind and `shlex.quote` every argument; a failing ID is rejected and logged (already in the plan). Covered by a regression test. | Resolved |
| R16 | Scope and time: 0h 46m was spent before M1, and M2 (ingestion) is the biggest risk to the schedule. | Prioritise AWS CUR CSV and Azure CSV first. JSON variants follow if on schedule, and the generic mapper keeps them cheap. | Resolved |

## C. Status check at M7 (2026-12-06)
The docs sweep compared each "Resolved" row with the code. Corrections:

| ID | What the row said | What is built | Status now |
|---|---|---|---|
| R8 | Cost falls back to `pricing/publicOnDemandCost` for covered usage | Field paths are candidate lists tried in order, so a fallback can be added in `config/ingestion_schemas.yaml`, but the default maps only `lineItem/UnblendedCost`, and a candidate is used only when the previous one is **missing**, not when it is 0. Savings for Savings Plan / RI-covered resources are understated. | Accepted (MVP limitation) |
| R9 | Monthly-granularity CUR is rejected | Not implemented. A monthly file ingests, but "active days" and "hours per day" are wrong for it, so the idle-VM and unattached-disk billing heuristics can mis-fire. Use daily or hourly exports. | Accepted (MVP limitation) |
| R10 | The dashboard shows the main currency and warns about others | The API and dashboard show **one section per currency** and never add currencies together, which avoids the problem without a warning. | Resolved |
| R11 | `.gz` is supported | Resolved in M8: `.csv.gz` and `.json.gz` are accepted for uploads and sync, with a decompressed-size cap (gzip-bomb guard). Parquet is still out of scope. | Resolved |
