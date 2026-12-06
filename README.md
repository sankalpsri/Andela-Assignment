# Cloud Cost Optimizer & Remediation Engine

FinOps tool. It ingests AWS and Azure billing exports (CSV/JSON), finds orphaned resources (unattached disks, idle public IPs, idle VMs, old snapshots) and **generates** the CLI commands and SDK code that decommission them. Commands run only when you ask: download a dry-run-by-default script, or use **Execute** on the Scripts page for approved findings (dry run first; a live run needs a typed confirmation, ADR 0004). A snapshot is taken first. Rule thresholds can be changed on the **Rules** page.

> **Status:** MVP complete (M1–M7) plus manual cloud billing sync (M8). ruff, mypy (strict), bandit, pip-audit and secret scanning are clean; coverage ≥ 95 %.

## What it does
1. **Upload** billing exports (AWS CUR legacy and 2.0, Azure cost details CSV and usage details JSON, optionally `.gz`), plus optional inventory and metrics files. The format is detected automatically. Or **sync** billing from the clouds with one click (see below).
2. **Analyse:** four rules (`unattached_disk`, `idle_public_ip`, `idle_vm`, `old_snapshot`) produce findings with a confidence (`high` from inventory or metrics, `suspected` from billing alone), evidence and estimated monthly savings.
3. **Review:** approve, ignore or reopen each finding; every change is audited with who, when and why.
4. **Remediate:** download a `.sh` or `.py` script for approved findings: snapshot first, destructive steps marked, VM deletion commented out, and **dry-run by default**.

Use it from the **dashboard** or the **API** ([doc/api.md](doc/api.md), OpenAPI at `/docs`).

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
Start the API, then the dashboard in a second terminal. Try it with the files in `sample_data/` (Upload page, then **Run analysis**):
```powershell
.\scripts\run_api.ps1
.\scripts\run_dashboard.ps1       # http://localhost:8501
```
Pages: **Overview** (KPIs, savings by rule, provider and region), **Upload** (export files, run analysis), **Findings** (filter, evidence, remediation steps, audit trail, approve / ignore / reopen) and **Scripts** (download `.sh` or `.py`). Settings are in `config/dashboard.yaml` (`DASHBOARD_*`); see [doc/features/dashboard.md](doc/features/dashboard.md).

## Sync from cloud (optional)
Fetch billing exports straight from AWS (CUR / Data Export files in S3) or Azure (Cost Details API). Sync is **manual**: a **Sync now** button on the Upload page, or `POST /api/v1/sync`. There is no schedule. The button appears only when a source is configured:
```powershell
python -m uv sync --extra cloud                     # boto3 + azure-identity
$env:SYNC__AWS__BUCKET = "my-billing-exports"       # AWS source; also SYNC__AWS__PREFIX
$env:SYNC__AZURE__SCOPE = "/subscriptions/<id>"     # Azure source
```
Credentials come from the standard AWS and Azure chains (`AWS_PROFILE`, `az login`, environment variables or a role), never from app settings; read-only access is enough. All keys are in `.env.example` and [doc/configuration.md](doc/configuration.md); permissions are in [doc/security.md](doc/security.md). Fetched files go through the same checks as uploads, and files synced before are reported as `unchanged`.

## Sample data
```powershell
python -m uv run python scripts/generate_samples.py
```
This writes reproducible AWS and Azure billing, inventory and metrics files with planted waste to `sample_data/`. See [doc/features/sample-data.md](doc/features/sample-data.md).

## Postgres
Set `DATABASE_URL=postgresql+psycopg://user:pass@host:5432/db` in `.env` and run `python -m uv sync --extra postgres`. No code changes are needed.

## Quality checks
Run every gate at once (stops at the first failure):
```powershell
.\scripts\check.ps1
```
It runs, in order:
```powershell
python -m uv run ruff check .
python -m uv run ruff format --check .
python -m uv run mypy app scripts dashboard tests
python -m uv run bandit -q -c pyproject.toml -r app scripts dashboard
python -m uv run pip-audit
git ls-files -z | python -m uv run python scripts/scan_secrets.py
python -m uv run pytest --cov            # fails below 95 % coverage
```
Tests live in `tests/unit`, `tests/integration`, `tests/api`, `tests/dashboard` and `tests/quality`. The quality tests check the AGENTS.md rules (layers, size limits, banned calls) and that the docs match the code. Optional git hooks: `python -m uv run --with pre-commit pre-commit install`. See [doc/features/quality-gates.md](doc/features/quality-gates.md).

## Project layout
| Path | Contents |
|---|---|
| `app/` | API: `core` (pure domain), `db`, `providers` (read-only cloud billing sources), `schemas`, `api`, `config`, `bootstrap.py` |
| `dashboard/` | Streamlit app (talks to the API only) |
| `config/` | `defaults.yaml`, `dashboard.yaml`, export formats, remediation templates, sample-data spec |
| `scripts/` | Run and check scripts, sample generator, elapsed timer |
| `sample_data/` | Generated sample files and `expected_findings.json` |
| `doc/` | Architecture, configuration, API, security, ADRs, feature docs |

## Without uv
`pip install -r requirements-dev.txt`. These files are exported from `uv.lock` with exact pins. Regenerate them with `uv export` (see [doc/configuration.md](doc/configuration.md)).

## Docs
- [ARCHITECTURE.md](ARCHITECTURE.md): the original brief, verbatim
- [AGENTS.md](AGENTS.md): engineering standards
- [doc/](doc/README.md): the plan, architecture, configuration, API, risks and feature docs
- [prompts.md](prompts.md): prompt audit log
