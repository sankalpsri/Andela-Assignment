# ADR 0002: Inputs, Confidence Model and Generate-Only Remediation

- **Status:** Accepted; amended by [ADR 0003](0003-read-only-cloud-ingestion.md) (read-only billing sync is allowed; remediation stays generate-only)
- **Date:** 2026-12-05

## Context
The brief asks us to ingest AWS and Azure billing exports (CSV/JSON), find orphaned resources and generate decommission commands. Billing data alone cannot prove that a resource is orphaned: it has no attachment state and no CPU data.

## Decision
1. **Inputs.** Billing exports are required: AWS legacy CUR and Azure cost details, each as CSV or JSON. Two kinds of upload are optional:
   - **Inventory** in native formats: `aws ec2 describe-volumes` and `az disk list` JSON (milestone review C1, superseding R13).
   - **Metrics**: `provider, resource_id, avg_cpu_pct, period_days`.

   One upload may mix providers. `uploads.provider` is optional for inventory and metrics, and the provider is read from each row (C2).
2. **Confidence.** A finding is `high` when inventory or metrics confirm it, or when billing carries an explicit signal (AWS `PublicIPv4:IdleAddress`). It is `suspected` when it rests on billing heuristics alone. Each rule tries its evidence strategies in order, and the first verdict wins.
3. **Rules (MVP):** `unattached_disk`, `idle_public_ip`, `idle_vm`, `old_snapshot`.
   - The billing-only disk heuristic is limited to disk types billed per IO operation (R1).
   - The **Azure idle public IP** rule without inventory uses the resource-group heuristic: a public IP in a resource group with no billed VM is `suspected` (C4).
   - "Now" for age and idle checks is the latest charge date in the data, overridable in configuration (G1).
4. **Remediation is generate-only.** CLI and SDK steps come from configured templates.
   - A snapshot or backup is taken first, and dry-run is the default.
   - VM terminate or delete is emitted commented out, and only for `high` findings (R4b).
   - Only `approved` findings are exported.
   - Resource IDs are validated against patterns and shell-quoted.
5. **Canonical IDs.** Azure resource IDs are lower-cased at ingestion, because exports and `az` output use different casing (G2).

## Consequences
- The engine needs no cloud credentials and cannot cause damage on its own.
- Some waste can only ever be `suspected` without inventory. That limit shows in the UI and evidence.
- A new input format is a new `Normalizer`. A new rule is a new rule class plus configuration.

## Alternatives considered
- **Live cloud API scanning:** needs credentials and IAM setup, and is out of scope for the brief.
- **Executing remediation:** destructive and risky for an MVP. Rejected by the user.
