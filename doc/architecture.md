# Architecture

> Status: **Approved (proposed baseline)**. See [ADR 0001](adr/0001-baseline-architecture.md).

## Stack
- **API:** FastAPI + Pydantic v2
- **DB:** SQLite via SQLAlchemy 2.x (Postgres-ready through configuration)
- **Dashboard:** Streamlit (talks to the API only)
- **Config:** pydantic-settings (`CCO_` env prefix, `config/defaults.yaml`)
- **Logging:** structlog (JSON)
- **Resilience:** tenacity (retries), explicit timeouts

## Layers
See [AGENTS.md §1](../AGENTS.md#1-approved-architecture) for the dependency rules.

```
dashboard ─HTTP─► api ─► services ─► analyzers / remediators / providers ─► domain ◄─ repositories
```

## Persistence
- `app/db/database.py` `Database` owns the engine and the session factory. `session_scope()` is the unit of work: it commits on success, rolls back and raises `PersistenceError` on failure, and always closes.
- Backend differences (SQLite pragmas, `check_same_thread`, creating the DB directory) live in a dialect-profile map, so Postgres needs only a different `DATABASE_URL`.
- Tables are created in the FastAPI lifespan hook, and the engine is disposed on shutdown.
- Six tables: see [features/data-model.md](features/data-model.md).

## Core flow
1. **Ingest:** a `CloudProvider` (mock or AWS) returns resources and cost records, and repositories persist them.
2. **Analyze:** registered `Analyzer`s run over the resources and produce `Recommendation`s with estimated monthly savings.
3. **Review:** a user approves or rejects recommendations through the API or dashboard.
4. **Remediate:** the `Remediator` registered for the action type runs (dry-run by default), and an audit entry is written.

## Recommendation lifecycle
`OPEN → APPROVED → APPLIED` or `OPEN → REJECTED`. Failure path: `APPROVED → FAILED`. Transitions are enforced by a state map, not if/else.

_Update this file whenever the components or data flow change._
