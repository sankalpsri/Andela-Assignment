# Submission: Graduate Vibe Coding Challenge

**Candidate:** [Your full name]
**Project chosen:** Project 1, Cloud Cost Optimizer & Remediation Engine (FinOps)
**AI agent used end-to-end:** Claude Code (one tool for the whole build)

---

Dear Hiring Team,

Here is my submission for the Graduate Vibe Coding Challenge. I chose **Project 1: Cloud Cost Optimizer & Remediation Engine**. I worked as the architect and Claude Code was the engineer. I wrote and edited no code myself: every line of code, configuration, test and documentation was produced by the agent from my prompts.

## Final submission checklist

| Item | Status | Where |
|---|---|---|
| Tagle.ai "Tag" output summary | [Done / pending] | See **Tagle profile** below |
| Public GitHub repository with all source code | Done | https://github.com/sankalpsri/Andela-Assignment |
| `prompts.md` with the full audit log | Done | [`prompts.md`](prompts.md): every prompt, with real timestamps and elapsed time |
| AI-generated presentation deck (PPT or Markdown) | Done | [`doc/Cloud Cost Optimizer — FinOps Briefing for Management.pptx`](doc/) |
| All cloud resources decommissioned, accounts closed | [Confirmed] | See **Cloud resources confirmation** below |

## Tagle profile

- **My Tag:** [Architect / Enabler / Catalyst / …]
- **Summary:** [Paste the Tag summary from your tagle.ai profile page]

## What I built

A Python, API-first application that ingests AWS and Azure billing exports, finds orphaned and idle resources, and generates the exact CLI commands to decommission them. Every change goes through human approval.

- **Stack:** FastAPI (API), Streamlit (dashboard), SQLAlchemy on **SQLite** (free; Postgres also supported), Pydantic v2, structlog, uv.
- **Ingestion:** AWS and Azure billing exports in CSV and JSON (gzip too), seven export formats detected automatically, plus inventory and metrics files. Optional read-only sync pulls billing from AWS S3 (CUR) and the Azure Cost Details API.
- **Detection:** four rules: unattached disks, idle public IPs, idle VMs and old snapshots. Each finding comes with evidence, a confidence level and the estimated monthly saving. Thresholds live in configuration and can be tuned on a Rules page in the dashboard.
- **Remediation:** for each finding, the tool generates AWS CLI / Azure CLI commands and SDK equivalents, taking a backup before any destructive step. Scripts can be downloaded as a bash or a Python script.
- **Human-in-the-loop workflow:** findings are approved, ignored or reopened, one at a time or in bulk, and every action is recorded in an audit trail. Approved findings can be executed from the dashboard, with these guards:
  - dry run by default
  - a typed confirmation for a live run
  - allow-listed programs only, never through a shell
  - each finding runs once
  - a kill switch in configuration
- **Dashboard:** a savings headline, charts by rule, provider and region, the findings review, uploads, cloud sync, rules and scripts.

**Results on the bundled sample data:**
- All 13 planted waste items found; none of the 15 look-alike decoys flagged.
- $209.44 a month in potential savings, about 37% of average monthly spend.

## How I directed the AI

- **First prompt:** I used the required initial execution prompt word for word, as Turn 1 in `prompts.md`.
- **Standards first:** before any code, I had the agent write `AGENTS.md`. It sets out the engineering rules the agent then had to follow:
  - SOLID principles and no god classes
  - interface-based design, and dispatch maps instead of if/else chains
  - nothing hard-coded, with every value in configuration
  - structured logging, input validation and security
  - a mandatory pre-implementation assessment for every feature
- **Architecture first:** I had `ARCHITECTURE.md`, a project plan with milestones M1–M8, and Architecture Decision Records written before implementation. When a request conflicted with an earlier decision, the agent stopped and asked me, and my decision was recorded as a new ADR. Example: executing remediation commands versus generate-only (ADR 0004).
- **Review loops:** I asked for a milestone review to find gaps and conflicts, then for a senior-designer UX review of the dashboard. I chose which findings to act on.
- **Quality gates:** one script runs ruff, mypy (strict), bandit, pip-audit, detect-secrets and pytest with a 95% coverage floor. The final state is **645 tests passing with 99% coverage**.

## Timeline

- **Timer start:** 2026-12-05 18:54 UTC (stored in `.timer_start`; elapsed time comes from the system clock, not estimates).
- **MVP (milestones M1–M7):** completed at **3h 44m**, inside the 4–6 hour target.
- **After the MVP:**
  - cloud billing sync (M8)
  - two UX revisions
  - rule customisation
  - bulk approval
  - guarded execution of approved remediation
  - the presentation decks
- **Last build turn (Turn 31, the management deck):** 12h 27m after the first prompt, within the 16-hour maximum.
- **This write-up (Turn 32):** prepared at 17h 12m by the system clock, after a break of about 4h 45m with no work in between. The clock was never paused, so every gap is included in these figures.

## Cloud resources confirmation

The application was built and tested without creating any cloud resources:
- Analysis runs on exported billing files and the bundled sample data.
- Automated tests use fakes and never call AWS or Azure.
- No live remediation command was ever run during development.

[I confirm that I created no AWS or Azure resources for this challenge / I confirm that all AWS and Azure resources I created for this challenge have been deleted and the accounts closed.]

## How to run

```
python -m uv sync
.\scripts\run_api.ps1          # API on http://127.0.0.1:8000 (OpenAPI at /docs)
.\scripts\run_dashboard.ps1    # dashboard on http://localhost:8501
```
Then upload the files in `sample_data/` on the Upload page and click **Run analysis**.

The README has the full quick start, sample data, the optional cloud sync and the quality checks. The detailed design is in `doc/` (architecture, configuration, API, security and ADRs).

Thank you for your time. I would be glad to walk you through the project.

Kind regards,
[Your full name]
[Email] · [Phone]
