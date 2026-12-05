<!-- Project brief, saved verbatim as provided by the user (Turn 3 prompt + plan feedback). Do not edit.
     The detailed, evolving design lives in doc/ (doc/PROJECT_PLAN.md, doc/architecture.md). -->

# Brief

Let's create the plan for the Project with following details:
Project: Cloud Cost Optimizer & Remediation Engine
Focus: FinOps. Build an application that ingests AWS/Azure billing exports (JSON/CSV) to identify
"orphaned" resources (e.g., unattached disks, idle VMs). The tool must generate the specific CLI
commands or API logic required to decommission the waste

Done when: I'm happy with the plan

| Requirement 								  | Feature 																					 |
|					 ---					  |												---												 |
| Ingest AWS/Azure billing exports (CSV/JSON) | Upload API + per-provider normalizers into one FOCUS-inspired schema 						 |
| Identify orphaned resources 				  | Rule engine: unattached disks, idle public IPs, idle VMs, old snapshots 					 |
| Generate decommission CLI/API logic 		  | Command templates per provider; dry-run default; snapshot-first; approved-only script export |
| Python, API-first                           | FastAPI under /api/v1, OpenAPI at /docs; dashboard is an API client only 					 |
| Free database 							  | SQLite via SQLAlchemy; Postgres by changing DATABASE_URL 									 |
| Dashboard 								  | Streamlit: savings KPIs, findings, approve/ignore, script download 							 |

## 3. Architecture
Upload → Normalizer (AWS | Azure) → DB → Rule engine → Findings → Human approval → Script generator
Layers: app/api (routes) · app/core (pure logic, no web/DB imports) · app/db · app/schemas · dashboard/ · tests/

## 4. Data model
- uploads(id, provider, kind[billing|inventory|metrics], filename, row_count, uploaded_at)
- line_items(id, upload_id, provider, resource_id, resource_type, service_name, region, usage_type, charge_period_start, billed_cost, currency)
- inventory(provider, resource_id, resource_type, state, attached_to, created_at)
- metrics(provider, resource_id, avg_cpu_pct, period_days)
- findings(id, rule_id, provider, resource_id, est_monthly_savings, confidence[high|suspected], evidence, status[open|approved|ignored])
- audit_events(id, finding_id, action, note, at)
