# Cloud Cost Optimizer & Remediation Engine

FinOps tool. It ingests AWS and Azure billing exports (CSV/JSON), finds orphaned resources (unattached disks, idle public IPs, idle VMs, old snapshots) and **generates** the CLI commands and SDK code that decommission them. Commands are produced, never run; dry-run is the default and a snapshot is taken first.

> **Status:** M5 done. Upload files with `POST /api/v1/uploads`, run `POST /api/v1/analysis/run`, review findings (`/api/v1/findings`, approve / ignore / reopen with an audit trail) and read KPIs at `/api/v1/summary`, and download a dry-run-by-default remediation script for approved findings from `/api/v1/remediation/script` (see [doc/api.md](doc/api.md)). M6 done: a Streamlit dashboard does all of this in the browser. M7 (hardening and docs sweep) is next.

## Quick start (uv)
```powershell
python -m pip install --user uv     # once, if uv is not installed
python -m uv sync                   # creates .venv from uv.lock
copy .env.example .env              # optional; defaults work as-is
python -m uv run uvicorn app.api.main:app --port 8000
```
- Health: http://127.0.0.1:8000/api/v1/health
- OpenAPI UI: http://127.0.0.1:8000/docs

## Dashboard
Start the API, then the dashboard in a second terminal:
```powershell
.\scripts\run_api.ps1
.\scripts\run_dashboard.ps1       # http://localhost:8501
```
Pages: **Overview** (KPIs, savings by rule, provider and region), **Upload** (export files, run analysis), **Findings** (filter, evidence, remediation steps, audit trail, approve / ignore / reopen) and **Scripts** (download `.sh` or `.py`). Settings are in `config/dashboard.yaml` (`DASHBOARD_*`); see [doc/features/dashboard.md](doc/features/dashboard.md).

## Sample data
```powershell
python -m uv run python scripts/generate_samples.py
```
This writes reproducible AWS and Azure billing, inventory and metrics files with planted waste to `sample_data/`. See [doc/features/sample-data.md](doc/features/sample-data.md).

## Postgres
Set `DATABASE_URL=postgresql+psycopg://user:pass@host:5432/db` in `.env` and run `python -m uv sync --extra postgres`. No code changes are needed.

## Quality checks
```powershell
python -m uv run pytest --cov
python -m uv run ruff check .
python -m uv run mypy app scripts dashboard tests
python -m uv run bandit -c pyproject.toml -r app scripts dashboard
python -m uv run pip-audit
```

## Without uv
`pip install -r requirements-dev.txt`. These files are exported from `uv.lock` with exact pins. Regenerate them with `uv export` (see [doc/configuration.md](doc/configuration.md)).

## Docs
- [ARCHITECTURE.md](ARCHITECTURE.md): the original brief, verbatim
- [AGENTS.md](AGENTS.md): engineering standards
- [doc/](doc/README.md): the plan, architecture, configuration, API, risks and feature docs
- [prompts.md](prompts.md): prompt audit log
