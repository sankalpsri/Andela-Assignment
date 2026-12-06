# Feature: Rule customization (Rules page)

| Field | Value |
|---|---|
| Status | Done |
| Owner | |
| Last updated | 2026-12-06 |

## 1. Pre-Implementation Assessment (mandatory, AGENTS.md §2)
1. **Problem & scope:**
   - Rule thresholds lived only in `config/defaults.yaml`, so changing them meant editing configuration and restarting the API.
   - The user asked for a menu item where the rules can be customized.
   - **In scope:** turn each rule on or off and change its numeric thresholds from the dashboard, with the values saved and used by the next analysis run.
   - **Out of scope:** editing patterns, resource types or global settings (`days_per_month`, `savings_window_days`, …), per-user rule sets, and deleting findings of a disabled rule.
2. **Acceptance criteria:**
   - A **Rules** menu item lists every rule with an Enabled switch and one input per numeric parameter, showing the default and the bounds.
   - Save stores the values (who and when) and survives an API restart. Invalid values are refused with the reason. Reset to defaults removes the customization.
   - The next analysis uses the saved values: a disabled rule produces no findings, and a changed threshold changes the findings.
3. **Architecture fit:**
   - Core: `app/core/rules/overrides.py` (pure: discover parameters, validate, apply) and `app/core/rules/settings_service.py` (`RuleSettingsService`, `ConfiguredRuleEngine`). `AnalysisService` now takes a `RuleEngineSource` and builds the engine per run.
   - DB: `RuleOverrideRow` (`rule_overrides` table) and `SqlRuleOverrideStore`. API: `app/api/routes/rules.py`, `app/schemas/rules.py`. Dashboard: `views/rules.py`, `RulesClient`, `RulesApi`.
   - Wired in `app/bootstrap.py`. No ADR: the layers are unchanged.
4. **Interfaces:**
   - Port `RuleOverrideStore` (`all`, `save`, `delete`) and `RuleEngineSource.build()`.
   - API `GET /rules`, `PUT /rules/{rule_id}`, `DELETE /rules/{rule_id}` (new, additive).
5. **Configuration:**
   - None on the API: the defaults and bounds are the existing `rules.*` and its pydantic constraints.
   - Dashboard: `labels.params` (parameter names).
6. **Data:** a new table `rule_overrides` (rule_id PK, is_enabled, params JSON, updated_by, updated_at). It is created automatically for existing databases (`create_all` adds missing tables). At most one row per rule.
7. **Failure modes:**

   | Failure | Handling |
   |---|---|
   | Unknown rule | 404 |
   | Unknown parameter, value out of range, decimal for an integer | 422 with the field and reason; nothing saved |
   | A saved value no longer valid after a config change | `ValidationError` (422) on list and analysis, naming the field; Reset fixes it |
   | No reviewer name | Dashboard disables Save and Reset; API requires `X-Actor` on PUT |
8. **Security & privacy:**
   - Values are validated against the same pydantic models as the YAML defaults.
   - Only numbers can be changed (no regex input, so no ReDoS).
   - The actor is stored but not logged.
9. **Performance:** one small table read per analysis run and per Rules page load (≤ number of rules rows).
10. **Test plan:**
    - Unit (`test_rule_overrides.py`): discovery and bounds, validation, apply, merge, reset, engine rebuild.
    - Integration: saved settings change the next analysis on the samples.
    - API (`test_rules_and_execution_api.py`): list, save, reset, validation.
    - Dashboard: Rules page (save, reset, gating, run analysis), client and contract tests.
11. **Risks & alternatives:**
    - Writing changes back to `config/defaults.yaml` was rejected: it would need file writes from the API, wouldn't record who changed what, and would mix committed defaults with runtime choices.
    - Removing a disabled rule's existing findings was rejected: it would drop human reviews. They stay, and the rule simply stops refreshing them.
12. **Docs impact:** this file, `api.md`, `configuration.md`, `architecture.md`, `security.md`, `data-model.md`, `CHANGELOG.md`, `doc/README.md`.

## 2. Design
```
Rules page ──PUT /rules/{id}──► RuleSettingsService.update ─► with_params (pydantic bounds) ─► rule_overrides
Upload/Run analysis ──► AnalysisService.run ─► ConfiguredRuleEngine.build ─► apply_overrides(rules.*, rule_overrides) ─► build_rules
```
- Tunable rules are the rule groups of `RulesConfig` (each a `RuleConfig`). Tunable parameters are their `int` / `float` fields. A new rule with a new config group shows up on the page with no code change.
- An update merges with what was saved before. The stored values are the explicit ones, and every other value follows the YAML defaults.

## 3. Interfaces & API Endpoints
See [api.md](../api.md).

## 4. Configuration
`labels.params` in `config/dashboard.yaml` (see [configuration.md](../configuration.md)).

## 5. Error Cases
See §1.7.

## 6. Tests
See §1.10.

## 7. Change History
| Date | Change |
|---|---|
| 2026-12-06 | Initial version. |
