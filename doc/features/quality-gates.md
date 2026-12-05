# Feature: Quality Gates and Docs Sweep (M7)

| Field | Value |
|---|---|
| Status | Done (M7) |
| Owner | Claude (Lead Architect session) |
| Last updated | 2026-12-06 |

## 1. Pre-Implementation Assessment (AGENTS.md §2)
1. **Problem & scope:** make the AGENTS.md rules checkable by machine, close the remaining test and tooling gaps, and bring every doc in line with the code. **Out of scope:** CI pipelines (there is no remote repository), new product features, and the known limitations listed in §5.
2. **Acceptance criteria:**
   - One command runs every gate (`scripts/check.ps1`): ruff lint and format, mypy strict on `app`, `scripts`, `dashboard` and `tests`, bandit, pip-audit, secret scan, pytest with coverage.
   - Coverage covers `app`, `dashboard` and `scripts` and fails below 95 % (AGENTS asks for 80 % on `app/core`).
   - Tests enforce the layer rules, the size and nesting limits, the bans (`print`, `eval`, `pickle`, unsafe YAML, swallowed exceptions, `os.environ` outside settings) and docs consistency (every setting documented, `.env.example` valid, links resolve, every feature doc indexed, every API route in `api.md`, every run script in the README).
   - Every public module, class and function has a docstring (ruff `D`, Google convention).
   - Secret scanning runs against a reviewed baseline; a new secret fails the scan.
3. **Architecture fit:** tests in `tests/quality/` (architecture, checker self-tests, docs) and `tests/unit/test_dev_scripts.py`; `scripts/check.ps1`, `scripts/scan_secrets.py`, `.pre-commit-config.yaml`, `.secrets.baseline`; `dashboard/logging_setup.py`. Small refactors with no behaviour change: `scripts/elapsed.py` (pure `format_elapsed` / `report`), `dashboard/views/upload.py` (`upload_files`), `scripts/sample_generator/aws.py` (`_describe_volume` moved out of the class to keep it under 200 lines). No ADR.
4. **Interfaces:** none public. `upload_files(api, files, kind, provider_choice)` and `configure_logging(settings)` inside the dashboard.
5. **Configuration:** `DASHBOARD_LOGGING__LEVEL`, `DASHBOARD_LOGGING__FORMAT` (the dashboard logging left open in M6). Tool settings live in `pyproject.toml`.
6. **Data:** none. The sample data stays byte-identical (a test regenerates it and compares).
7. **Failure modes:**

   | Failure | Handling |
   |---|---|
   | A gate fails | `check.ps1` stops at the first failing gate with its exit code |
   | A checker passes vacuously (e.g. a bad AST walk) | Checker self-tests feed it known violations (`tests/quality/test_checkers.py`) |
   | A string that only looks like a secret (`user:pass` placeholders, header names) | Reviewed and marked `is_secret: false` in `.secrets.baseline`; a test keeps every baseline entry reviewed |
8. **Security:** detect-secrets added to the dev group and gates; bandit and pip-audit clean; `.env.example` is tested to hold no uncommented secret values.
9. **Performance:** the quality tests parse about 160 files once (`functools.cache`) and run in under a second.
10. **Test plan:** `tests/quality/test_architecture.py`, `test_checkers.py`, `test_docs.py`; `tests/unit/test_dev_scripts.py`; gap tests in `tests/unit/test_normalizers.py` (JSON tags, schema provider source), `tests/integration/test_db_failures.py`, `tests/dashboard/test_upload_and_logging.py`.
11. **Risks & alternatives:**
    - `import-linter` for layer rules was rejected: a 30-line AST test covers our rules with no new dependency and also checks sizes and bans.
    - The `pre-commit` framework is not a project dependency: `.pre-commit-config.yaml` uses local hooks that call the pinned tools through uv, and `check.ps1` runs the same gates without it.
12. **Docs impact:** this file, README, `doc/README.md`, `architecture.md`, `security.md`, `configuration.md`, `risks.md`, `milestone-review.md`, `dashboard.md`, `PROJECT_PLAN.md` (one broken link), `CHANGELOG.md`.

## 2. Design
| Rule (AGENTS.md) | Enforced by |
|---|---|
| §1 layers point inward; dashboard is API-only; app never imports tooling | `test_layer_dependencies_point_inward`, `test_concrete_classes_are_built_in_the_composition_root_only` |
| §3.2 class ≤ 200 lines, ≤ 10 public methods, ≤ 5 constructor deps; functions ≤ 40 lines; complexity ≤ 10 | `test_no_god_classes`, `test_functions_are_short`, ruff `C901` |
| §3.4 nesting ≤ 3 | `test_nesting_depth_is_limited` |
| §4 settings injected, not read from `os.environ` | `test_environment_is_read_only_by_settings` |
| §5 docstrings, types, Decimal money | ruff `D`, mypy strict, `test_money_is_never_float_in_core_and_schemas` |
| §6 no bare or silent `except` | `test_no_bare_or_silently_swallowed_exceptions` |
| §7 no `print` | ruff `T20`, `test_no_unsafe_or_unstructured_calls_in_product_code` |
| §9 no `eval`/`pickle`/unsafe YAML; secrets | same test; bandit; detect-secrets |
| §13 docs current | `tests/quality/test_docs.py` |
| §14 coverage | `fail_under = 95` over `app`, `dashboard`, `scripts` |

## 3. Running it
```powershell
.\scripts\check.ps1                                    # every gate, stops at the first failure
python -m uv run --with pre-commit pre-commit install  # optional: run the gates on each commit
```

## 4. Configuration
Tool settings: `pyproject.toml` (`[tool.ruff]`, `[tool.mypy]`, `[tool.coverage]`, `[tool.bandit]`). Dashboard logging: [configuration.md](../configuration.md#dashboard-configdashboardyaml).

## 5. Known limitations found in the sweep
Recorded in [risks.md](../risks.md): R8 (no covered-usage cost fallback by default), R9 (monthly-granularity CUR is not rejected), R11 (no `.gz`). Lines left uncovered are `if __name__ == "__main__"` guards and the Streamlit file-upload form, which `AppTest` cannot drive (its logic is in `upload_files`, which is tested).

### Found and fixed while wiring the gates
- `tests/unit/test_remediation_scripts.py` passed under Git Bash but failed under WSL bash: text-mode stdin on Windows sent CRLF. Fixed by sending bytes.
- detect-secrets exits 3 when it only refreshes baseline line numbers; `scan_secrets.py` re-runs once so only new secrets fail the gate.
- `doc/risks.md` claimed R8, R9 and R11 were handled; corrected (risks.md §C).

## 6. Tests
See §1.10. Totals after M7: 428 tests, 99 % coverage (`scripts/check.ps1` green from PowerShell and Git Bash).

## 7. Change History
| Date | Change |
|---|---|
| 2026-12-06 | Quality gates, docs sweep (M7). |
