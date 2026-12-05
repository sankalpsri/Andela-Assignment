# Milestone Review: gaps and conflicts (2026-12-05, elapsed 1h 59m)

> Sections 1–5 are the review written at Turn 10 and are kept as history. The final status is in §6.

This compares [PROJECT_PLAN.md](PROJECT_PLAN.md) §12 against the repo at commit `8cfc043`.

## 1. Milestone status
| # | Milestone (plan) | Est. | Status | What is done | What is missing |
|---|---|---|---|---|---|
| M1 | Scaffold: uv, settings, logging, core models, Protocols, errors, DB session, bootstrap, `/health` | 40m | **~60%** | uv, settings, `/health`, errors, enums, full data model and DB session (pulled forward from later milestones), 9 tests | structlog logging with correlation ID and redaction; core `Protocol` interfaces; `app/bootstrap.py`; `config/defaults.yaml` layer; dev tooling (ruff, mypy, bandit, pip-audit, pytest-cov) |
| M2 | Sample generator, normalizers and readers, upload service and API | 70m | **~35%** | Sample generator, done to your spec | CSV/JSON readers, AWS and Azure billing normalizers, inventory and metrics normalizers, upload service, `POST /uploads` |
| M3 | Aggregator, evidence strategies, 4 rules, analysis API | 55m | 0% | | All |
| M4 | Findings workflow and summary API | 25m | 0% | Tables and schemas only | All |
| M5 | Remediation templates, generators, safety checks, script export | 45m | 0% | | All |
| M6 | Streamlit dashboard | 45m | 0% | | All |
| M7 | Tests and coverage, linters, docs sweep, README | 35m | ~15% | Tests are written per feature as we go | Tooling, coverage report, final docs sweep |

**Schedule:** about 3h 50m of planned work remains, so the finish lands around **5h 50m**. That is inside the 4–6h goal but leaves no slack.

## 2. Conflicts: the plan or brief disagrees with what was built or specified since
| ID | Conflict | Detail |
|---|---|---|
| C1 | **Inventory format** | The plan (§4, and R13 accepted) says inventory is our own generic CSV/JSON. Your Turn 7 spec made it native `aws ec2 describe-volumes` and `az disk list` JSON, which is what the samples now contain. The ingestion design has to change to native adapters. |
| C2 | **Metrics upload mixes providers** | `metrics.csv` has a `provider` column per row (AWS and Azure in one file), but `uploads.provider` is a single required enum. One upload can't hold two providers. |
| C3 | **Billing columns are thinner than the plan assumes** | AWS has 6 columns, with no `UsageAmount`, `CurrencyCode`, `LineItemType` or account. Azure has 6 columns, with no `MeterSubCategory`, `MeterName`, `Quantity`, `Tags` or subscription column. Effects:<br>(a) `line_items.currency` is required, but no sample carries a currency.<br>(b) The R7 line-item-type filter and R8 cost fallback can't run.<br>(c) The R1 "zero IO" disk heuristic can't run (no Azure meter names).<br>(d) The idle-VM billing fallback can only use data-transfer **cost**, not GB. |
| C4 | **Azure idle public IP rule** | The plan (§5) says "billed with no bandwidth", but no bandwidth signal exists in your columns. The sample assumes a resource-group heuristic instead: a public IP in a resource group with no billed VM gives `suspected`. |
| C5 | **No JSON billing samples** | The brief requires CSV/JSON billing ingestion and the plan's generator was to write both. Your Turn 7 spec asked for CSV billing only, so the JSON billing normalizers would have nothing to test against. |
| C6 | **AGENTS.md doesn't match the approved layout** | AGENTS.md §1 describes `domain/`, `providers/`, `analyzers/`, `remediators/`, `repositories/` and `services/`; the brief and approved plan use `app/api`, `app/core`, `app/db` and `app/schemas`. §4 mandates a `CCO_` env prefix, but the brief requires a bare `DATABASE_URL`. |
| C7 | **Stale docs** | `doc/architecture.md` still describes a mock or AWS *provider* and an `OPEN→APPROVED→APPLIED/REJECTED` lifecycle, where the approved one is open/approved/ignored. ADR 0001 hasn't been updated for `app/` and uv, and ADR 0002 (planned) isn't written. PROJECT_PLAN §10 still names `samples/generate.py`. |

## 3. Gaps: things not decided anywhere yet
| ID | Gap | Proposed default |
|---|---|---|
| G1 | **Analysis reference date.** "Old snapshot" and "idle for N days" need a "now". Using the wall clock makes results drift every day, while the sample data ends on 2026-11-30. | Use the latest `charge_period_start` in the data, overridable in config. |
| G2 | **Canonical Azure IDs.** Billing uses lower case; inventory and metrics use mixed case. | Lower-case all Azure resource IDs at ingestion (store canonical form). |
| G3 | **`resource_type` is required in `line_items`, but neither export has it.** | Derive it from config patterns: AWS usage type (`EBS:VolumeUsage*` → disk, and so on), Azure ARM provider path (`Microsoft.Compute/disks` → disk). |
| G4 | **Resource group** is needed by C4 but is not a `line_items` column. | Parse it from the Azure ARM ID at rule time (no schema change). |
| G5 | **AWS region prefixes on usage types** (`EU-…`) | Classification patterns match an optional prefix. |
| G6 | **API authentication** (`X-API-Key`, plan §8) | Not started. Keep it in M4. |
| G7 | **No `.env` support check for Postgres** | Only the DDL compile is tested. It is acceptable for the MVP to note this in the README. |

## 4. Decisions (user, 2026-12-05)
| Item | Decision | Work it creates |
|---|---|---|
| C3, C5 | **Extend the samples.** Keep the 6 requested columns and add AWS `lineItem/UsageAmount`, `lineItem/CurrencyCode`, `lineItem/LineItemType` and Azure `MeterSubCategory`, `Quantity`, `BillingCurrency`. Also write JSON versions of both billing files. | Generator update, before the M2 normalizers |
| C2 | **Allow mixed-provider uploads.** `uploads.provider` becomes optional for metrics and inventory uploads, and the provider is read from each row. | Data-model change, with tests updated |
| C4 | **Use the resource-group rule for Azure idle public IPs.** A public IP in a resource group with no billed VM is flagged as `suspected`. This replaces "billed with no bandwidth" in PROJECT_PLAN §5. | Plan update; implemented in M3 |
| C1 | Follows from the Turn 7 spec: ingestion gets **native adapters** for `describe-volumes` and `az disk list`. R13 is superseded. | M2 design |
| C6, C7 + M1 leftovers | **Fix now, before ingestion.** Align AGENTS.md with the `app/` layout and `DATABASE_URL`; refresh architecture.md, PROJECT_PLAN and ADR 0001, and write ADR 0002. Finish M1: structlog with correlation ID and redaction, core Protocols, bootstrap, and ruff/mypy/pytest-cov. | Next step |
| G1–G5 | The proposed defaults are adopted unless the user objects: reference date = latest charge date; Azure IDs lower-cased at ingestion; `resource_type` derived from config patterns; resource group parsed from the ARM ID; optional region prefix in usage-type patterns. | M2/M3 |

## 5. Status after Turn 10
Done: C1 (design), C2, C3, C5, C6 and C7, plus the M1 leftovers. C4 and G1–G5 are folded into the plan and ADR 0002, and will be implemented in M2/M3.

## 6. Final status (M7, 2026-12-06)
| # | Milestone | Status | Commit | Feature doc |
|---|---|---|---|---|
| M1 | Scaffold | Done | `36cca0a` and earlier | [architecture.md](architecture.md) |
| M2 | Sample data, ingestion | Done | `36cca0a` | [ingestion](features/ingestion.md), [sample-data](features/sample-data.md) |
| M3 | Rule engine | Done | `159c15b` | [rule-engine](features/rule-engine.md) |
| M4 | Findings workflow, summary | Done | `3d2a276` | [findings-workflow](features/findings-workflow.md) |
| M5 | Remediation | Done | `758adfd` | [remediation](features/remediation.md) |
| M6 | Dashboard | Done | `53a3d4d` | [dashboard](features/dashboard.md) |
| M7 | Quality gates, docs sweep | Done | this commit | [quality-gates](features/quality-gates.md) |

Known limitations carried forward: [risks.md §C](risks.md) (R8, R9, R11), no database migrations yet (D11), SQLite sums in floating point (findings-workflow §5).
