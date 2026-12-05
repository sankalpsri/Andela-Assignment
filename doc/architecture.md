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

## Core flow
1. **Ingest:** a `CloudProvider` (mock or AWS) returns resources and cost records, and repositories persist them.
2. **Analyze:** registered `Analyzer`s run over the resources and produce `Recommendation`s with estimated monthly savings.
3. **Review:** a user approves or rejects recommendations through the API or dashboard.
4. **Remediate:** the `Remediator` registered for the action type runs (dry-run by default), and an audit entry is written.

## Recommendation lifecycle
`OPEN → APPROVED → APPLIED` or `OPEN → REJECTED`. Failure path: `APPROVED → FAILED`. Transitions are enforced by a state map, not if/else.

_Update this file whenever the components or data flow change._
