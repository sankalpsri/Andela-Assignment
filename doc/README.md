# Documentation Index

Cloud Cost Optimizer & Remediation Engine. The rules for keeping these docs current are in [../AGENTS.md](../AGENTS.md) §13.

| Doc | Purpose |
|---|---|
| [PROJECT_PLAN.md](PROJECT_PLAN.md) | Approved MVP plan and milestones |
| [milestone-review.md](milestone-review.md) | Mid-project review (Turn 10) and final milestone status |
| [risks.md](risks.md) | Risk & ambiguity register (proposals awaiting approval) |
| [architecture.md](architecture.md) | Layers, components, data flow |
| [configuration.md](configuration.md) | Every configuration key |
| [api.md](api.md) | REST API overview |
| [security.md](security.md) | Secrets, IAM, threat notes |
| [features/](features/) | One doc per feature (start from `_TEMPLATE.md`) |
| [adr/](adr/) | Architecture Decision Records |
| [CHANGELOG.md](CHANGELOG.md) | Change history |

## Features
Add a row here for each new feature doc.

| Feature | Doc | Status |
|---|---|---|
| Data model (persistence) | [features/data-model.md](features/data-model.md) | Done |
| Sample data generator | [features/sample-data.md](features/sample-data.md) | Done |
| Ingestion (uploads) | [features/ingestion.md](features/ingestion.md) | Done |
| Rule engine (analysis) | [features/rule-engine.md](features/rule-engine.md) | Done |
| Findings workflow and summary | [features/findings-workflow.md](features/findings-workflow.md) | Done |
| Remediation (commands and scripts) | [features/remediation.md](features/remediation.md) | Done |
| Dashboard (Streamlit) | [features/dashboard.md](features/dashboard.md) | Done |
| Quality gates and docs sweep | [features/quality-gates.md](features/quality-gates.md) | Done |
| Cloud billing sync (manual, AWS S3 / Azure Cost Details) | [features/cloud-sync.md](features/cloud-sync.md) | Done |
| Rule customization (Rules page) | [features/rule-customization.md](features/rule-customization.md) | Done |
| Execute approved remediation (Scripts page) | [features/remediation-execution.md](features/remediation-execution.md) | Done |
