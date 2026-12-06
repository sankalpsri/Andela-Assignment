# Feature: Rule Engine (analysis → findings)

| Field | Value |
|---|---|
| Status | Done (M3) |
| Owner | Claude (Lead Architect session) |
| Last updated | 2026-12-06 |

## 1. Pre-Implementation Assessment (AGENTS.md §2)
1. **Problem & scope:** turn the ingested line items, inventory and metrics into **findings** for four rules: `unattached_disk`, `idle_public_ip`, `idle_vm` and `old_snapshot`. Each finding carries a confidence (`high` or `suspected`), readable evidence and an estimated monthly saving. **Out of scope:** listing, approving or ignoring findings and the summary KPIs (M4); remediation commands (M5); auto-closing findings that are no longer detected (see §7).
2. **Acceptance criteria:**
   - After all files in `sample_data/` are ingested, `POST /api/v1/analysis/run` produces **exactly** the 13 findings in `expected_findings.json` (same rule, resource and confidence), and none of the 15 decoys.
   - Re-running analysis does not duplicate findings and keeps a finding's status and `created_at`.
   - An error in one rule or on one resource is reported in the result and does not stop the others.
   - Every threshold and window is configuration.
3. **Architecture fit:**
   - `app/core/rules/` (pure): `config` (rule settings), `profile` (`UsageStats`, `ResourceProfile`, `AnalysisContext`), `aggregator` (`UsageAggregator`), `base` (`Verdict`, `EvidenceStrategy`, `Rule`), `strategies/` (inventory, billing, metrics, topology), `rule` (`EvidenceRule`), `catalog` (rule builders registry), `engine` (`RuleEngine`), `models` and `service` (`AnalysisService`).
   - `app/core/records.py`: `FindingRecord`. `app/core/interfaces.py`: `AnalysisDataSource`, `FindingRepository`, `AnalysisRepositories`, and `UnitOfWork` becomes generic.
   - `app/db/upsert.py` (shared bulk upsert), `app/db/analysis_repositories.py`, generic `SqlUnitOfWork`.
   - `app/api/routes/analysis.py`, `app/schemas/analysis.py`, wiring in `app/bootstrap.py`. No ADR: this follows the approved plan §5.
4. **Interfaces:**
   - `EvidenceStrategy.assess(profile, context) -> Verdict | None` (None = no opinion; the next strategy is asked).
   - `Rule.rule_id`, `Rule.resource_types`, `Rule.evaluate(profile, context) -> FindingRecord | None`.
   - `RuleEngine.run(context) -> EngineResult`; `AnalysisService.run() -> AnalysisReport`.
   - `POST /api/v1/analysis/run` → 200 `AnalysisReportRead`. New endpoint, nothing changed in existing contracts.
5. **Configuration:** `rules.*` in `config/defaults.yaml` (all listed in [configuration.md](../configuration.md)): `enabled`, `reference_date`, `days_per_month`, `savings_window_days`, `active_within_days`, `resource_group_patterns`, and one group per rule.
6. **Data:** no schema change. Findings are upserted on the existing unique key `(rule_id, provider, resource_id)`; `status` and `created_at` are kept on update.
7. **Failure modes:**

   | Failure | Handling |
   |---|---|
   | Unknown rule id in `rules.enabled`, invalid regex or threshold | `ConfigurationError` / settings validation error at startup |
   | A strategy raises on one resource | Caught at the engine boundary, logged with `exc_info`, reported as a `RuleFailure` (rule, resource, error type); other resources and rules continue |
   | No data uploaded | Empty result; the reference date falls back to the clock |
   | DB failure | `PersistenceError` → 503; the findings write is one transaction |
   | Resource billed in the past but not recently (deleted) | Skipped: last charge older than `active_within_days` before the reference date |
8. **Security:** read-only analysis; no external calls; evidence holds IDs and numbers only (no tags or PII). No user input other than the request itself.
9. **Performance:** one O(n) pass over line items into a dict keyed by `(provider, resource_id)`; inventory and metrics are joined by dict lookup; rules see only the profiles of their resource types (index by type). Overall O(n + r·s) for n line items, r resources and s strategies. Line items are streamed with `yield_per(chunk_size)`.
10. **Test plan:**
    - Unit: aggregator (usage stats, first/last seen, reference date, stale filter, resource groups, savings average), every strategy (waste, clear, abstain), `EvidenceRule` chaining, rule catalog, engine isolation.
    - Integration: ingest every sample file and compare the analysis with `expected_findings.json`; re-run keeps status.
    - API: `POST /analysis/run` on samples and on an empty DB.
11. **Risks & alternatives:**
    - One hand-written class per rule with if/else over the available data was rejected: an ordered chain of evidence strategies keeps each signal testable alone and lets a rule gain a new signal by adding a strategy.
    - A rule DSL in YAML was rejected as over-engineering for four rules; rules are composed in code (`catalog.py`) and only their parameters are configuration.
12. **Docs impact:** this file, `configuration.md`, `api.md`, `architecture.md`, `doc/README.md`, `CHANGELOG.md`, `README.md`.

## 2. Design
```
AnalysisService.run()
  └─ UnitOfWork:
       data source ─► UsageAggregator.build(line_items, inventory, metrics) ─► AnalysisContext
       RuleEngine.run(context): for rule in enabled rules
           for profile in context.of_types(rule.resource_types)       # dict index, no scan
               rule.evaluate(profile) ─► first strategy with a Verdict wins
       FindingRepository.upsert(findings)                             # status and created_at kept
```
- **`ResourceProfile`** (one per `(provider, resource_id)`): resource type, region, resource group (G4), currency, per-usage-type stats (cost, quantity, active days), first and last billed day, active days, average daily cost over the last `savings_window_days`, plus the inventory record and metric if any.
- **Reference date (G1):** `rules.reference_date` if set, else the latest billed day in the data, else today (clock).
- **Verdicts are three-way:** *waste* (creates a finding with the strategy's confidence), *clear* (definitely not waste; stops the chain) or *no opinion* (`None`; ask the next strategy). "Clear" is what keeps decoys out: a busy VM's metrics clear it before any billing heuristic can guess.
- **Savings:** `avg_daily_cost × days_per_month`, added to the evidence with its currency.

### Rules (strategy chains, first verdict wins)
| Rule | Resource types | Strategy chain |
|---|---|---|
| `unattached_disk` | disk | `InventoryAttachment` (high) → `MeteredIo` (suspected, IO-metered types only, R1) |
| `idle_public_ip` | public_ip | `UsagePattern` (high: `PublicIPv4`/`ElasticIP` `IdleAddress`; clear: `InUseAddress`) → `InventoryAttachment` (high) → `ResourceGroupPeer` (suspected: no VM billed in the IP's resource group, C4/G4, R3) |
| `idle_vm` | vm | `CpuMetric` (high below `cpu_threshold_pct` over ≥ `min_period_days`, else clear) → `ComputeWithoutNetwork` (suspected: ≥ `min_hours_per_day` compute and ≤ `max_network_gb_per_day` out, only where a network usage pattern is configured, R4) |
| `old_snapshot` | snapshot | `InventoryAge` (high) → `BilledAge` (suspected: first billed ≥ `max_age_days` before the reference date, R5) |

### Decisions and deviations
| # | Decision | Why |
|---|---|---|
| E1 | **Azure has no IO-metered disk patterns** in the default config, although PROJECT_PLAN §5 lists "Azure Standard HDD/SSD" for the billing heuristic. | Our Azure `usage_type` is `MeterSubCategory`, which is the same for a disk's storage and its transactions, so "zero IO" can't be seen and every Standard disk would be flagged. Azure disks therefore need inventory. Patterns can be added in config if `MeterName` is mapped later. |
| E2 | **The VM billing heuristic only runs for providers with a network usage pattern** (AWS by default). | Azure VM line items carry no bandwidth meter, so "no network" would be true for every Azure VM. |
| E3 | **Resources not billed within `active_within_days` of the reference date are skipped.** | They are already deleted; flagging them would produce commands for resources that no longer exist. Inventory-only resources (no billing) are still analyzed. |
| E4 | Metrics without a billed or inventoried resource are ignored. | There is nothing to decommission and no type to pick a rule. |

## 3. Interfaces & API
`POST /api/v1/analysis/run` → `{reference_date, resources_analyzed, findings_total, findings_by_rule: {rule_id: {high, suspected}}, failures: [{rule_id, resource_id, error}]}`. See [api.md](../api.md).

## 4. Configuration
See `rules.*` in [configuration.md](../configuration.md).

## 5. Error Cases
See §1.7. Rule failures never fail the request; they are listed in `failures`.

## 6. Tests
- `tests/unit/test_rule_aggregator.py`, `test_rule_strategies.py`, `test_rule_engine.py`.
- `tests/integration/test_analysis_service.py`: samples vs `expected_findings.json`, idempotent re-run.
- `tests/api/test_analysis_api.py`.

## 7. Known limitations
- Findings that are no longer detected stay as they are; closing them automatically is left for the findings workflow (M4).
- Savings are not converted between currencies (R10); each finding's evidence names its currency.

## 8. Change History
| Date | Change |
|---|---|
| 2026-12-06 | Initial rule engine (M3). |
| 2026-12-06 | `AnalysisService` builds its engine per run from the customizable settings (`RuleEngineSource`); see [rule-customization.md](rule-customization.md). |
