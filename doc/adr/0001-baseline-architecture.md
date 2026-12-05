# ADR 0001: Baseline Architecture

- **Status:** Accepted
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
