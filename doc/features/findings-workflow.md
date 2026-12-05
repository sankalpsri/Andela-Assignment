# Feature: Findings Workflow and Summary

| Field | Value |
|---|---|
| Status | Done (M4) |
| Owner | Claude (Lead Architect session) |
| Last updated | 2026-12-06 |

## 1. Pre-Implementation Assessment (AGENTS.md §2)
1. **Problem & scope:** let a person review findings: list and filter them, see one with its evidence and audit trail, and **approve**, **ignore** or **reopen** it. Every change is written to the audit trail with who, what, when, before and after. Add a **summary** of spend and savings for the dashboard. Add the API key from PROJECT_PLAN §8. **Out of scope:** remediation commands and script export (M5), the dashboard (M6), auto-closing findings that are no longer detected.
2. **Acceptance criteria:**
   - `GET /findings` filters by provider, rule, status, confidence and minimum savings, paginated, largest savings first.
   - `GET /findings/{id}` returns the finding and its audit events, oldest first; unknown id → 404.
   - `POST /findings/{id}/{approve|ignore|reopen}` follows the configured transition map. A transition that is not allowed returns 409, and nothing is written.
   - Every successful transition writes one audit event with actor, action, note, time, `from_status` and `to_status`. A missing or invalid `X-Actor` header returns 422.
   - Re-running analysis keeps the status (already guaranteed by M3) and the audit trail.
   - `GET /summary` reports, per currency: total spend and its period, potential and approved monthly savings, and breakdowns by rule, provider and region; plus finding counts by status.
   - With `security.api_key` set, every `/api/v1` route except `/health` needs `X-API-Key`; a wrong or missing key returns 401.
3. **Architecture fit:**
   - `app/core/findings/` (pure): `config`, `models`, `service` (`FindingService`), `summary` (`SummaryService`). `app/core/paging.py` (shared `Page`). Ports in `app/core/interfaces.py`.
   - `app/db/finding_repositories.py`; new columns in `app/db/models.py`.
   - `app/api/routes/findings.py`, `summary.py`; `app/api/security.py` (API key), `app/api/actor.py` (actor header).
   - Schemas in `app/schemas/finding.py`, `audit_event.py`, `summary.py`. Wiring in `app/bootstrap.py`. No ADR: this is the approved plan.
4. **Interfaces:**
   - `FindingStore` (`get`, `list_page`, `set_status`, `add_audit_event`, `savings_groups`), `SpendReader.spend_by_currency`, `WorkflowRepositories`.
   - `FindingService.list_page / get / apply(finding_id, action, actor, note)`; `SummaryService.summary()`.
   - Endpoints in §3. Backward compatible: existing endpoints unchanged; `FindingRead` gains `currency`.
5. **Configuration:** `findings.transitions`, `summary.potential_statuses`, `summary.approved_statuses`, `security.api_key`, `security.api_key_header`, `security.anonymous_environments`, `http.actor_header`, `http.actor_pattern`.
6. **Data:** `findings.currency` (R10) and `audit_events.from_status`, `audit_events.to_status` (before/after, AGENTS §9). Tables are created at startup and there are no migrations yet (D11), so an existing database file must be recreated. Indexes on `findings(status)` and `findings(rule_id)` already exist.
7. **Failure modes:**

   | Failure | Handling |
   |---|---|
   | Unknown finding id | `NotFoundError` → 404 |
   | Transition not allowed from the current status | `ConflictError` → 409, nothing written |
   | Status changed by someone else between read and write | Conditional `UPDATE … WHERE status IN (allowed)`; 0 rows → `ConflictError` → 409 |
   | Missing or malformed `X-Actor`, note too long, bad filter | `ValidationError` / Pydantic → 422 |
   | Missing or wrong API key | `AuthenticationError` → 401 |
   | No API key outside an anonymous environment | Settings validation fails at startup |
   | DB failure | `PersistenceError` → 503; status change and audit event are one transaction |
8. **Security & privacy:**
   - API key is a `SecretStr`, compared in constant time (`hmac.compare_digest`), never logged.
   - The actor may be a name or an email (PII): it is stored in the audit trail but never logged. Logs record finding id, action and statuses only.
   - The audit trail is append-only: there is no update or delete endpoint for it.
   - Filters are bound parameters through the ORM.
9. **Performance:** list is one filtered, paginated query plus a count; detail is one query plus the audit events (`selectinload`, no N+1); summary is two `GROUP BY` queries, O(groups) work in Python.
10. **Test plan:**
    - Unit: transition rules, summary assembly from groups, config validation, API-key and actor dependencies.
    - Integration: `FindingService` approve/ignore/reopen with audit, 404 and 409, concurrent-change guard, analysis re-run keeps status and audit; `SummaryService` on the samples.
    - API: list, filters, pagination, detail, transitions, 401/404/409/422, summary.
11. **Risks & alternatives:**
    - Three hard-coded endpoints with their own if/else were rejected: one `POST /findings/{id}/{action}` driven by the configured transition map adds an action without code changes to the route.
    - Summing savings in SQL loses exactness on SQLite (no decimal type): accepted for KPIs. Postgres sums exactly; see §5.
12. **Docs impact:** this file, `api.md`, `configuration.md`, `architecture.md`, `security.md`, `data-model.md`, `doc/README.md`, `CHANGELOG.md`, `README.md`, `.env.example`.

## 2. Design
- **Transitions are data.** `findings.transitions` maps each action (`approve`, `ignore`, `reopen`) to the statuses it may start from and the status it leads to. `FindingService.apply` looks the action up, checks the current status, updates with a conditional `UPDATE`, and appends the audit event, all in one unit of work.
- **Actor (R12):** the `X-Actor` header (name configurable), checked against `http.actor_pattern`. The dashboard sends the configured user name.
- **Summary:** spend comes from `line_items` grouped by currency; savings come from `findings` grouped by `(currency, status, rule, provider, region)`. `SummaryService` folds those groups into per-currency totals and the three breakdowns through a dimension map. Statuses that count as "potential" and "approved" savings are configuration (default: potential = open + approved, approved = approved; ignored findings count toward neither).
- **API key:** a router-level dependency on all `/api/v1` routers except health.

## 3. API
| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/findings` | `provider`, `rule_id`, `status`, `confidence`, `min_savings`, `limit`, `offset` |
| GET | `/api/v1/findings/{id}` | `{finding, audit}` |
| POST | `/api/v1/findings/{id}/approve` · `/ignore` · `/reopen` | Header `X-Actor`; optional body `{"note": "..."}` |
| GET | `/api/v1/summary` | `{findings_by_status, currencies: [{currency, total_spend, period_start, period_end, potential_monthly_savings, approved_monthly_savings, breakdowns: {rule, provider, region}}]}` |

## 4. Configuration
See [configuration.md](../configuration.md).

## 5. Error Cases and Limits
- See §1.7.
- On SQLite, `SUM` over money runs in floating point (about 15 significant digits), so summary totals can differ from exact sums in the last decimal places. Per-finding values stay exact. Postgres sums `NUMERIC` exactly.
- Findings whose resource has no billing data have no currency and zero savings; they count in `findings_by_status` but not in the currency groups.

## 6. Tests
- `tests/unit/test_findings_config.py`, `test_summary_service.py`, `test_api_guards.py`.
- `tests/integration/test_finding_service.py`.
- `tests/api/test_findings_api.py`, `test_summary_api.py`.

## 7. Change History
| Date | Change |
|---|---|
| 2026-12-06 | Findings workflow, audit before/after, summary, API key (M4). |
