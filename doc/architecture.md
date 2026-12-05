# Architecture

> Status: **Approved.** Brief: [../ARCHITECTURE.md](../ARCHITECTURE.md). Decisions: [ADR 0001](adr/0001-baseline-architecture.md), [ADR 0002](adr/0002-inputs-confidence-and-generate-only.md).

## Stack
| Concern | Choice |
|---|---|
| Dependencies and venv | uv (`pyproject.toml` + `uv.lock`; pinned `requirements*.txt` exported) |
| API | FastAPI + Pydantic v2, `/api/v1`, OpenAPI at `/docs` |
| Database | SQLAlchemy 2. SQLite by default; Postgres by changing `DATABASE_URL` |
| Dashboard | Streamlit (API client only) |
| Configuration | pydantic-settings: env, then `.env`, then `config/defaults.yaml` |
| Logging | structlog JSON, correlation ID, redaction of secrets |
| Quality | pytest + coverage, ruff, mypy (strict), bandit, pip-audit |

## Flow
```
Upload ─► Reader (CSV|JSON) ─► Normalizer (AWS CUR | Azure cost | describe-volumes | az disk list | metrics)
       ─► DB (line_items, inventory, metrics) ─► Rule engine ─► Findings ─► Human approval ─► Script generator
```

## Layers
| Path | Contents |
|---|---|
| `app/api/` | Routes, dependencies, `CorrelationIdMiddleware`, RFC 7807 error handlers (`errors.py`) |
| `app/core/` | `enums`, `records` (normalized data), `interfaces` (Protocols), `errors`, `time`. Ingestion, rules, remediation and services come in later milestones. **No framework imports.** |
| `app/db/` | `Database` (engine, `session_scope` unit of work, dialect profiles), ORM `models`, portable `types` |
| `app/schemas/` | Pydantic `Create`/`Read` DTOs |
| `app/config/` | `settings.py` (typed, YAML defaults), `logging.py` (structlog) |
| `app/bootstrap.py` | Composition root (`Container`: settings, database, clock) |
| `dashboard/` | Streamlit app (M6) |
| `scripts/` | `generate_samples.py` + `sample_generator/`, `elapsed.py` |

## Persistence
- `Database.session_scope()` is the unit of work: it commits on success, rolls back and raises `PersistenceError` on failure, and always closes.
- SQLite specifics (pragmas, `check_same_thread`, creating the DB directory) are chosen from a dialect-profile map.
- Tables are created at startup by `build_container`.
- Data model: [features/data-model.md](features/data-model.md).

## Findings lifecycle
`open → approved`, `open → ignored`, `approved → open`, `ignored → open`. Transitions are a configured map, and every transition writes an `audit_events` row with its actor (R12). Only `approved` findings are exported in remediation scripts.

## Observability
- Every request gets a correlation ID. A well-formed `X-Request-ID` header is accepted; otherwise one is generated. It is echoed in the response header, bound to every log line, and included in error bodies.
- One `http_request` log event per request records method, path, status and `duration_ms`.
- Values under sensitive keys (`password`, `token`, `database_url`, …; the list is configuration) are masked in all logs, including stdlib loggers.

_Update this file whenever components or data flow change._
