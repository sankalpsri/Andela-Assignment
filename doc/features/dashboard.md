# Feature: Dashboard (Streamlit)

| Field | Value |
|---|---|
| Status | Done (M6) |
| Owner | Claude (Lead Architect session) |
| Last updated | 2026-12-06 |

## 1. Pre-Implementation Assessment (AGENTS.md §2)
1. **Problem & scope:** a Streamlit UI over the API, with four pages: **Overview** (KPIs and savings breakdowns), **Upload** (upload files and run the analysis), **Findings** (filter, inspect evidence, audit trail and remediation steps; approve, ignore or reopen with a note) and **Scripts** (download the `.sh` or `.py` remediation script). **Out of scope:** user accounts and login (the API key and actor name come from configuration), editing findings other than their status, charts beyond simple bars.
2. **Acceptance criteria:**
   - The dashboard talks to the API **only** (nothing under `dashboard/` imports `app/`).
   - Every call has connect and read timeouts. Idempotent calls (GETs, running the analysis) are retried on transient errors (timeouts, connection errors, 429, 5xx) with exponential backoff and jitter; uploads and status changes are never retried.
   - API errors are shown as a friendly message (the problem `detail`), never a stack trace.
   - Status changes send the configured actor (`X-Actor`) and, if set, the API key.
   - The client works against the real API (contract test through FastAPI's TestClient).
3. **Architecture fit:**
   - `dashboard/config.py` (`DashboardSettings`, `config/dashboard.yaml`), `dashboard/api_client.py` (`ApiClient`, `ApiError`), `dashboard/context.py` (`DashboardApi` Protocol, `PageContext`), `dashboard/presenters.py` (pure formatting), `dashboard/views/` (one module per page), `dashboard/shell.py` (page map, sidebar, error boundary, client wiring) and `dashboard/app.py` (three-line entry point).
   - `scripts/run_dashboard.ps1`. No ADR: the plan already names Streamlit and an API-only client.
4. **Interfaces:** `DashboardApi` Protocol (the methods the pages use), implemented by `ApiClient`; pages are `render(ctx: PageContext)` functions registered in the `PAGES` map. No API change.
5. **Configuration:** `config/dashboard.yaml` with env overrides `DASHBOARD_*` (nested `__`): `title`, `api_base_url`, `api_prefix`, `api_key`, `api_key_header`, `actor_header`, `actor`, `logging.level`, `logging.format`, `timeout.connect_s`, `timeout.read_s`, `retry.max_attempts`, `retry.backoff_base_s`, `retry.backoff_max_s`, `page_size`. `DASHBOARD_CONFIG_FILE` overrides the file path.
6. **Data:** none.
7. **Failure modes:**

   | Failure | Handling |
   |---|---|
   | API down, timeout, 5xx, 429 on an idempotent call | Retried (`retry.max_attempts`, backoff with jitter, each retry logged at WARNING); then `ApiError` → friendly message |
   | 4xx (validation, 404, 409, 401) | `ApiError` with the API's `detail` → shown as an error or warning; not retried |
   | Non-JSON error body | `ApiError` with the HTTP reason phrase |
   | Invalid dashboard config | Fails at startup with a validation message |
8. **Security:** the API key is a `SecretStr`, sent only as a header and never logged or shown. The actor is sent as a header and not logged. Downloaded scripts are only offered for download, never executed.
9. **Performance:** one API call per widget action; findings are paginated with `page_size`; the HTTP client is created once per session (`st.cache_resource`).
10. **Test plan:**
    - Unit: settings loading and overrides; `ApiClient` with `httpx2.MockTransport` (headers, retries on 503 and timeouts for GETs, no retry for POST actions and 4xx, problem parsing, download filename); presenters.
    - Contract: `ApiClient` against the real FastAPI app (upload samples, analyze, list, approve, summary, plan, script).
    - UI: `streamlit.testing.v1.AppTest` with a fake API: each page renders, approve calls the API with the note, errors become messages.
11. **Risks & alternatives:**
    - A React front end was rejected: Streamlit is the approved stack and needs no build step.
    - `requests` was rejected in favour of `httpx2`, which the project already uses (FastAPI's TestClient), so the client can be contract-tested in-process.
12. **Docs impact:** this file, `configuration.md`, `architecture.md`, `security.md`, `README.md`, `doc/README.md`, `CHANGELOG.md`.

## 2. Design
```
dashboard/app.py ─► shell.main(): st.navigation over PAGES {overview, upload, findings, scripts} (one URL each), "Acting as", API badge
      │                 error boundary: ApiError → st.warning (404/409/422) or st.error (detail only)
      ▼
views/*.render(PageContext(api, data, sync, settings, actor, navigate)) ──► presenters (pure) ──► st widgets
      │
      ▼
ApiClient (findings, summary, scripts, health) · DataClient (uploads, analysis) · SyncClient (cloud sync)
  over one httpx2.Client: base URL, timeouts, X-API-Key, X-Request-ID; tenacity retries for idempotent calls
```
- **Retry policy is per call**, not global: GETs and `run_analysis` retry; `upload` and `act` don't (a retried upload would hit the duplicate guard, a retried approve would hit 409).
- **Correlation:** each call sends a fresh `X-Request-ID`, which the API echoes into its logs.
- **Status changes** call the API and rerun the page. The dashboard doesn't know the transition map: it offers only the actions in each finding's `allowed_actions` (computed by the API from `findings.transitions`), so the API stays the only source of truth. A 409 (e.g. someone else changed it first) is still shown as a warning.
- **Enum values** (providers, kinds, statuses, confidences, actions, script formats) are constants in `presenters.py`, because the dashboard may not import `app`. A contract test compares them with the API's OpenAPI enums.

### Decisions and deviations
| # | Decision | Why |
|---|---|---|
| D-M6-1 | Pages live in `dashboard/views/`, not `dashboard/pages/` as the assessment first said. | Streamlit treats a `pages/` folder next to the entry script as its own multipage app and would add duplicate navigation. |
| D-M6-2 | The run script sets `PYTHONPATH` to the project root. | `streamlit run` puts only the script's folder on the path, and the project is not installed as a package (`[tool.uv] package = false`). |
| D-M6-3 | Retry jitter equals `retry.backoff_base_s`. | tenacity's default jitter is 1 s, which would ignore small configured backoffs. No extra config key. |

## 2a. UX revision (review items 1–11, 2026-12-06)
Changes from the UX review of the running dashboard (see `prompts.md`, turns 24–25).

**Assessment (AGENTS §2)**
1. **Problem & scope:** the app worked but was hard to use: an upload limit that didn't match the API, actions offered that always fail, a shared default reviewer name in the audit trail, internal labels, a table with the deciding columns off-screen, a separate picker for the selected finding, no bulk actions, and a page-number box. **Out of scope:** review items 12–23 (Overview redesign, auto-detected uploads, Scripts page, navigation, chrome).
2. **Acceptance criteria:** the upload widget refuses files over `max_upload_mb`; only allowed actions are shown, with Approve as the primary button; review buttons are disabled until "Acting as" is filled in; rules, providers, dates and audit entries use readable labels and step titles have no R-codes; the table starts with Savings, Status, Confidence (status and confidence as coloured badges); clicking a row opens it, selecting several shows bulk actions; filters are dropdowns with chips and "Clear filters"; paging is Previous/Next with "1–25 of N"; the detail opens with a summary card and keeps the remediation steps and audit trail in collapsed sections.
3. **Architecture fit:** dashboard only (`views/findings.py`, `views/upload.py`, `views/overview.py`, `shell.py`, `presenters.py`, `config.py`), plus one additive API field. No ADR.
4. **Interfaces:** `FindingRead.allowed_actions: list[FindingAction]` (new, additive, backward compatible) on list, detail and action responses. `FindingService.allowed_actions(status)`.
5. **Configuration:** `max_upload_mb`, `resource_id_display_len`, `labels.{rules,providers,resource_types}`, `badge_colors.{status,confidence}`; `actor` now defaults to `null`.
6. **Data:** none.
7. **Failure modes:** a bulk action that fails for one finding is counted and logged, and the rest continue; a finding not allowing the action is skipped and counted. If an action empties the current page, the page steps back.
8. **Security & privacy:** the reviewer name is still sent only as `X-Actor` and never logged. Bulk actions go through the same API checks as single ones.
9. **Performance:** bulk actions make one API call per selected finding (at most one page, `page_size`).
10. **Test plan:** presenter unit tests (labels, dates, short IDs, rows, chips, bulk summary, step badges); AppTest page tests with selection injected through session state (AppTest cannot click dataframe rows); API test for `allowed_actions`.
11. **Risks & alternatives:** a dialog (`st.dialog`) for the details was rejected because it reopens on every rerun while a row stays selected; the details open below the table instead. Per-cell hover tooltips with the full resource ID are not available in `st.dataframe`, so the full ID is shown in the details.
12. **Docs impact:** this section, `configuration.md`, `api.md`, `CHANGELOG.md`.

**Deviations from the review text**
| # | Decision | Why |
|---|---|---|
| D-UX-1 | Details open below the table, not in a side panel. | Streamlit has no side panel; a dialog reopens on every rerun (see above). |
| D-UX-2 | Open findings are orange, not grey. | Grey made "open" and "ignored" look the same; orange marks what still needs a decision. Colors are configuration. |
| D-UX-3 | The full resource ID is in the details, not a hover tooltip. | `st.dataframe` has no per-cell tooltips. |
| D-UX-4 | Copy buttons were not added. | `st.code` already shows a copy button on hover. |

## 2b. UX revision (review items 12–23, 2026-12-06)
**Assessment (AGENTS §2)**
1. **Problem & scope:** the Overview showed numbers without telling the user what to do; its charts were vertical, unsorted and unlabelled. The upload form needed a manual kind per batch, analysis was a separate step, and uploads had no history. Cloud sync was invisible when not configured. The Scripts page needed two clicks and showed nothing before generating. Navigation was a radio with no URLs; the Streamlit toolbar showed Deploy; money had different formats. **Out of scope:** new API endpoints (the existing `GET /uploads` and `GET /health` are reused), chart drill-down by region (no region filter on findings).
2. **Acceptance criteria:**
   - 12: the Overview opens with "You could save X/month", its share of average monthly spend, and an approved-progress bar.
   - 13: breakdown charts are horizontal, sorted, labelled with values; clicking a rule or provider bar opens Findings filtered to it.
   - 14: a next-step prompt ("N findings are waiting for review" → **Review now**, or approved → **Get the script**).
   - 15–17: one **Import files** button; no kind/provider needed (detected per file, an override stays in a collapsed section); a table shows what each file was recognised as; the analysis runs after the import (configurable); recent uploads are listed; a rejected file does not stop the others.
   - 18: the sync section is always visible; when not configured it shows the setup steps and a disabled **Sync now**.
   - 19–20: Scripts lists the approved findings that go into the script, shows a dry-run callout, labels formats "Bash script (.sh)" / "Python script (.py)", and downloads in one click with a preview.
   - 21: each page has its own URL (Overview at `/`, then `/upload`, `/findings`, `/scripts`), browser Back works, Findings and Scripts show counts in the menu.
   - 22: no Deploy button or developer menu; the sidebar shows "API connected" / "API unreachable".
   - 23: money is shown to the cent with thousands separators everywhere, including the evidence lines generated by the API.
3. **Architecture fit:**
   - Core: `UploadRequest.kind` optional; `NormalizerRegistry.detect` matches across kinds when none is given.
   - API: `kind` form field optional (backward compatible).
   - Dashboard: `shell.py` (`st.navigation`), `api_client.py` (new `DataClient`, `ApiClient.health`), `context.py` (`DataApi`, `PageContext.data`, `PageContext.navigate`), `views/overview.py`, `views/upload.py`, `views/scripts.py`, `presenters.py`, `config.py`; `.streamlit/config.toml`.
   - No ADR: the layers do not change.
4. **Interfaces:**
   - `POST /api/v1/uploads`: `kind` optional. When omitted, the kind of the matching format is used. If the columns match formats of more than one kind, 422 asks for the kind.
   - `DataApi` Protocol: `upload(filename, content, kind | None, provider | None)`, `list_uploads(limit)`, `run_analysis()`. `DashboardApi.health()`.
   - `PageContext(api, data, sync, settings, actor, navigate)`.
5. **Configuration:** `days_per_month`, `recent_uploads`, `analyse_after_import`, `labels.formats` in `config/dashboard.yaml`; `.streamlit/config.toml` (`client.toolbarMode = "viewer"`, `browser.gatherUsageStats = false`).
6. **Data:** none.
7. **Failure modes:**
   - A rejected file shows its error in the import table and the others continue.
   - The analysis is not run when no file was imported.
   - The menu counts and the API badge fall back quietly when the API is down; the page shows the error.
   - Sync status unknown (API error): a caption instead of the button.
   - Ambiguous detection without a kind: 422 with a message asking for the kind.
8. **Security & privacy:** no new inputs reach the API beyond the existing upload form; the `health` call carries no credentials beyond the usual API key header.
9. **Performance:**
   - The Overview makes one `GET /summary` per run plus one `GET /health`.
   - Scripts makes one `GET /findings?status=approved` page (capped by `page_size`) and one script download per format change.
   - Upload history is one `GET /uploads?limit=recent_uploads`.
10. **Test plan:**
    - API tests: detection without `kind` for every sample file; error naming all kinds.
    - Client tests: `DataClient` and `health` against MockTransport; the contract test uploads every sample without a kind.
    - AppTest: URL per page, API badge, headline and next step, chart click (selection injected through session state), Scripts table and formats, sync setup steps, upload history.
    - Presenter unit tests for every new formatter.
11. **Risks & alternatives:**
    - Plotly charts were considered; Altair is already bundled with Streamlit and supports point selection, so no new dependency.
    - Removing Kind/Provider entirely was rejected: a file whose columns match no known format needs a manual choice (see D-UX-5).
12. **Docs impact:** this section, `configuration.md`, `api.md`, `architecture.md`, `ingestion.md`, `CHANGELOG.md`.

**Deviations from the review text**
| # | Decision | Why |
|---|---|---|
| D-UX-5 | Kind and Provider are not removed; they are in a collapsed "Override detection" section, defaulting to auto-detect. | Detection covers every known format, but a user may still need to force the kind when columns match more than one kind or none. |
| D-UX-6 | The sync section is shown when not configured, with a disabled button and setup steps (it was hidden before, by the M8 design). | Review item 18; the change is in the UI only, the API is unchanged. |
| D-UX-7 | Only rule and provider bars are clickable; region bars are not. | The findings API has no region filter; adding one is an API change outside this scope. |
| D-UX-8 | The "% of monthly spend" uses `days_per_month` (dashboard config) to turn the billing period's spend into a monthly average. | The summary gives total spend over the period, not a monthly figure. The value should match the API's `rules.days_per_month`. |
| D-UX-9 | The Streamlit toolbar is set to `viewer` mode, not removed. | It hides Deploy and the developer menu; the remaining menu (print, about) is harmless. |

## 3. Running it
```powershell
.\scripts\run_api.ps1          # terminal 1
.\scripts\run_dashboard.ps1    # terminal 2 → http://localhost:8501
```

## 4. Configuration
See [configuration.md](../configuration.md#dashboard-configdashboardyaml).

## 5. Error Cases
See §1.7.

## 6. Tests
`tests/dashboard/` (115 tests): `test_config.py`, `test_api_client.py` (MockTransport), `test_api_contract.py` (real app through TestClient, plus enum check), `test_presenters.py`, `test_app.py`, `test_findings_page.py`, `test_sync_page.py`, `test_upload_and_logging.py`. Page tests use `AppTest` with `fakes.FakeApi` injected into the `dashboard_api`, `dashboard_data` and `dashboard_sync` session slots and open a page by setting `dashboard_nav`; table and chart clicks are injected through their widget keys in session state.

## 7. Change History
| Date | Change |
|---|---|
| 2026-12-06 | Initial dashboard (M6). |
| 2026-12-06 | M7: dashboard logging configured (`logging.level`, `logging.format`; stderr through the `dashboard` logger); upload loop moved to `upload_files` so it is unit-tested. |
| 2026-12-06 | M8: Upload page accepts `.gz` and has a **Sync from cloud** section, shown only when `GET /sync/sources` returns a source; **Sync now** calls `POST /sync` (not retried, `timeout.sync_read_s`). Sync calls live in `SyncClient` / `SyncApi` (`PageContext.sync`). See [cloud-sync.md](cloud-sync.md). |
| 2026-12-06 | **Rules** page (rule customization) and an **Execute** section on Scripts, which now lists every approved finding with row selection. See [rule-customization.md](rule-customization.md) and [remediation-execution.md](remediation-execution.md). |
| 2026-12-06 | UX revision (§2b): savings headline with approved progress; sorted, labelled, clickable Altair charts; next-step prompt; one **Import files** button with per-file detection, import table, analysis after import and recent uploads; sync setup steps; Scripts shows what is exported, format labels, one-click download, dry-run callout; `st.navigation` with one URL per page and counts; viewer toolbar and API badge; money to the cent. New `DataClient` / `DataApi`. |
| 2026-12-06 | UX revision (§2a): upload limit matches the API; allowed actions only (Approve primary); reviewer name required; readable labels and dates; decision columns first with status/confidence badges; click-to-select rows with bulk approve/ignore/reopen; rule dropdown, filter chips, Clear filters; Previous/Next paging; summary card with collapsed remediation and audit sections. |
