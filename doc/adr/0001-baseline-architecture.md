# ADR 0001: Baseline Architecture

- **Status:** Accepted (amended 2026-12-05)
- **Date:** 2026-12-06

## Context
We need an API-first cloud cost optimizer MVP in 4–6 hours, using a free database and a dashboard, that can be extended with more cloud providers, rules and remediation actions.

## Decision
- A layered, ports-and-adapters design: domain interfaces, with providers, analyzers, remediators and repositories as adapters.
- FastAPI for the API, SQLite through SQLAlchemy, and a Streamlit dashboard that uses the API only.
- Registries for provider, analyzer and remediator implementations (Open/Closed, no type switches).
- A mock provider by default. The AWS provider is optional.

## Consequences
- Adding a rule, provider or action means adding a class and a registry entry.
- SQLite limits concurrent writes. That is acceptable for the MVP, and Postgres is a configuration change.
- The dashboard depends on the API being up.

## Alternatives considered
- **Django:** heavier, and slower to build an MVP with.
- **React dashboard:** more polish, but takes far longer.
- **Postgres via Docker:** adds setup friction for reviewers.

## Amendment (2026-12-05)
- **Layout** follows the brief: `app/api`, `app/core` (pure; Protocols in `app/core/interfaces.py`), `app/db`, `app/schemas`, `app/config`, plus `app/bootstrap.py` as the composition root. This replaces the earlier `domain/ providers/ analyzers/ remediators/` naming.
- **uv** manages dependencies and the venv. Pinned `requirements*.txt` files are exported from `uv.lock`.
- **No cloud provider adapters.** Input comes from uploaded billing exports, inventory and metrics (ADR 0002), not from live cloud APIs or a mock provider.
- **Configuration:** env (bare `DATABASE_URL`, nested `__`), then `.env`, then `config/defaults.yaml`. There is no `CCO_` prefix.
