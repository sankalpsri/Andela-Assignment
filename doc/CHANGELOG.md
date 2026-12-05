# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]
### Added
- Project scaffold: uv (`pyproject.toml`, `uv.lock`), pinned `requirements.txt` / `requirements-dev.txt`, `.gitignore`, `.env.example`, README stub.
- FastAPI app factory with `GET /api/v1/health`; typed settings (`app/config/settings.py`); pytest test for health.
- `ARCHITECTURE.md` (verbatim brief), `doc/risks.md` (risk register), `scripts/elapsed.py`.
- Data model (SQLAlchemy 2) in `app/db/`: `uploads`, `line_items`, `inventory`, `metrics`, `findings`, `audit_events`. Enums for provider, kind, confidence and status. Exact `Decimal` money and UTC-aware datetimes. Tables created on startup.
- Pydantic `Create`/`Read` schemas for every table in `app/schemas/`. New settings `DATABASE_ECHO`, `DATABASE_POOL_PRE_PING`, `SQLITE_JOURNAL_MODE`. Optional `postgres` extra (psycopg).
- Sample data generator (`scripts/generate_samples.py`, `config/sample_data.yaml`). It writes `sample_data/` with 13 planted findings, 15 decoys and `expected_findings.json`. Seeded and byte-reproducible.
### Changed
- `.gitattributes` forces LF line endings (CRLF only for Windows scripts), so committed sample files match the generator's output byte for byte on every OS.
- Plan revised with the approved risks R1 (disk heuristic only for IO-metered types), R4b (VM terminate/delete step commented out, high confidence only), R6 (line-item upsert on a natural key) and R12 (`actor` on audit events).
- `.timer_start` re-based to the first user message timestamp (2026-12-05T18:54:15.843Z).
- `AGENTS.md` engineering standards and agent operating rules.
- `doc/` structure: index, architecture, configuration, API, security, feature template, ADR 0001.
- `prompts.md` audit log and `.timer_start`.
- `doc/PROJECT_PLAN.md`: approved MVP plan (uv, FastAPI, SQLite, Streamlit; 4 rules; generate-only remediation).
