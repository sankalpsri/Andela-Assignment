# Feature: Remediation (generated decommission commands)

| Field | Value |
|---|---|
| Status | Done (M5) |
| Owner | Claude (Lead Architect session) |
| Last updated | 2026-12-06 |

## 1. Pre-Implementation Assessment (AGENTS.md §2)
1. **Problem & scope:** for each finding, **generate** (never run, ADR 0002) the steps that decommission the resource: a backup first where one exists, then the delete, as both a CLI command and a Python SDK call. Export the steps of all **approved** findings as one `.sh` or `.py` script that is **dry-run by default**. **Out of scope:** running anything against a cloud, IAM setup, Terraform output, auditing exports (no cloud state changes).
2. **Acceptance criteria:**
   - 8 generators, one per (provider, resource type): AWS and Azure × disk, public IP, VM, snapshot.
   - Disks are snapshotted before deletion; VMs are stopped (AWS: plus an AMI) and their terminate/delete step is commented out and emitted only for `high` findings (R4b).
   - A resource ID that doesn't match the configured pattern for its kind is rejected (e.g. `vol-1; rm -rf /`) and never reaches a command; every value in a command is shell-quoted (CLI) or a Python literal (SDK).
   - `GET /findings/{id}/remediation` returns the plan; `GET /remediation/script?format=sh|py` returns a script for approved findings only, 422 when there are none.
   - The `.sh` passes `bash -n` and the `.py` compiles; both only print commands unless `DRY_RUN=0`.
3. **Architecture fit:**
   - `app/core/remediation/` (pure): `config` (template models), `models`, `base` (`RemediationGenerator`, `ScriptRenderer`), `generator` (`TemplateGenerator`), `registry`, `scripts/` (`shell`, `python`, `common`), `service` (`RemediationService`).
   - `config/remediation_templates.yaml`; loader `app/config/remediation.py`.
   - `app/api/routes/remediation.py` (plan and script), schemas `app/schemas/remediation.py`, wiring in `app/bootstrap.py`. No ADR: ADR 0002 and plan §6 cover it.
4. **Interfaces:**
   - `RemediationGenerator.key`, `.generate(finding) -> RemediationPlan` (raises `RemediationError`).
   - `ScriptRenderer.format`, `.media_type`, `.extension`, `.render(bundle) -> str`.
   - `RemediationService.plan(finding_id)`, `.script(format) -> RenderedScript`.
   - New endpoints only; no existing contract changes.
5. **Configuration:** `remediation.templates_file`, `remediation.dry_run_default`, `remediation.export_page_size`, `remediation.filename_prefix`; the templates file holds `backup_name_template`, `region_patterns` and the generator specs.
6. **Data:** none (reads findings).
7. **Failure modes:**

   | Failure | Handling |
   |---|---|
   | No generator for the finding's provider/type | `RemediationError` → 422 for a single plan; skipped (listed in the script header) during export |
   | Resource ID doesn't match the kind's pattern (possible injection) | `RemediationError`, warning logged without the raw ID; 422 / skipped |
   | Region missing or invalid but a step needs it | `RemediationError` → 422 / skipped |
   | No approved findings, or none could be generated | `ValidationError` → 422 |
   | Unknown finding | 404 |
   | Invalid templates file (bad YAML, unknown placeholder, duplicate generator) | `ConfigurationError` at startup |
8. **Security:**
   - Generate-only; dry-run default is configuration (`remediation.dry_run_default: true`).
   - Two layers against injection: IDs must fully match strict per-kind patterns, and every substituted value is `shlex.quote`d (CLI) or `repr`'d (SDK). Template text comes only from the committed config file.
   - Free text from data (currency, rule ids) appears only in script comments, with non-printable characters removed, so it can't break out of a comment line.
   - Only `approved` findings are exported. Destructive steps are marked `[DESTRUCTIVE]`; VM terminate/delete stays commented out.
9. **Performance:** O(approved findings × steps); findings are read in pages of `export_page_size`.
10. **Test plan:**
    - Unit: template config validation, each of the 8 generators on a sample ID (steps, order, quoting), R4b gating, rejected IDs (injection strings), region handling, registry, both renderers (dry-run default, commented steps, comment sanitizing, `bash -n`, `compile`).
    - Integration: export from the analyzed samples after approvals; skipped findings.
    - API: plan, 404/422, script download (headers, content), 422 with no approvals.
11. **Risks & alternatives:**
    - One Python class per (provider, type) was rejected: the 8 generators are instances of one `TemplateGenerator` built from config, so a new resource kind is a YAML entry.
    - Jinja2 was rejected: `string.Template` has no logic or attribute access, so templates can't do anything but substitute quoted values.
12. **Docs impact:** this file, `api.md`, `configuration.md`, `architecture.md`, `security.md`, `doc/README.md`, `CHANGELOG.md`, `README.md`.

## 2. Design
```
RemediationService.plan(id)  ─► FindingStore.get ─► GeneratorRegistry[(provider, type)].generate(finding)
RemediationService.script(f) ─► approved findings (paged) ─► generate each (errors → skipped)
                              ─► ScriptBundle ─► renderers[f].render(bundle)
```
- **`TemplateGenerator(spec)`:** `id_pattern.fullmatch(resource_id)` both validates and extracts named parts (`volume_id`, `resource_group`, `name`, …). Variables: those parts, `resource_id`, `finding_id`, `backup_name` (from `backup_name_template`) and `region` when it matches the provider's `region_patterns`. Each step's `cli` and `sdk` are `string.Template`s.
- **Step flags:** `destructive` (marked in output), `commented` (emitted as a comment for a human to uncomment), `min_confidence` (omitted below it).
- **Shell script:** `DRY_RUN="${DRY_RUN:-1}"` and a `run()` wrapper that prints `printf %q`-quoted commands in dry-run and executes them only with `DRY_RUN=0`. `set -euo pipefail` stops at the first failure.
- **Python script:** the same `DRY_RUN` switch; `run(title, code, action)` prints the call in dry-run and calls the lambda otherwise. Clients (`boto3`, `azure-mgmt-compute`, `azure-mgmt-network`) are imported lazily, so a dry-run needs no SDK installed.

### Generated steps
| Kind | AWS | Azure |
|---|---|---|
| Disk | `create-snapshot` → **`delete-volume`** | `az snapshot create` → **`az disk delete`** |
| Public IP | **`release-address`** | **`az network public-ip delete`** |
| VM | `stop-instances` → `create-image` → *`terminate-instances` (commented, high only)* | `az vm deallocate` → *`az vm delete` (commented, high only)* |
| Snapshot | **`delete-snapshot`** | **`az snapshot delete`** |

**Bold** = destructive.

### Decisions and deviations
| # | Decision | Why |
|---|---|---|
| X1 | **No `--dry-run` flag on AWS commands**; dry-run means the script prints the commands and calls nothing. | Plan §6 combined both, but with the `run()` wrapper the flag would never reach AWS. Printing only is uniform across clouds and needs no credentials. |
| X2 | **No OS-disk snapshot step for Azure VMs.** | `az vm delete` keeps the OS disk by default, and finding the OS disk ID needs a live `az vm show` that would run even in dry-run. The commented delete step says the disk is kept. |
| X3 | **Public IPs have no backup step.** | An address can't be snapshotted; the step title says it can't be recovered. |

## 3. API
| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/findings/{id}/remediation` | Plan with steps `{title, cli, sdk, is_destructive, is_commented}` for any finding |
| GET | `/api/v1/remediation/script?format=sh\|py` | Attachment; approved findings only |

## 4. Configuration
See [configuration.md](../configuration.md) and `config/remediation_templates.yaml`.

## 5. Error Cases
See §1.7.

## 6. Tests
- `tests/unit/test_remediation_generators.py`, `test_remediation_scripts.py`.
- `tests/integration/test_remediation_service.py`.
- `tests/api/test_remediation_api.py`.

## 7. Change History
| Date | Change |
|---|---|
| 2026-12-06 | Initial remediation (M5). |
| 2026-12-06 | Commands of approved findings can be executed from the API (ADR 0004); see [remediation-execution.md](remediation-execution.md). Plans and scripts are unchanged. |
