# Feature: Execute approved remediation (Scripts page)

| Field | Value |
|---|---|
| Status | Done |
| Owner | |
| Last updated | 2026-12-06 |

## 1. Pre-Implementation Assessment (mandatory, AGENTS.md §2)
1. **Problem & scope:**
   - The Scripts page only offered a script download. The user asked for it to show **all** approved findings and an option to **execute** the commands from there, and chose **live execution** (ADR 0004).
   - **Out of scope:** scheduling, rollback, per-user roles, running the SDK snippets, and running steps that are commented out on purpose.
2. **Acceptance criteria:**
   - The Scripts page lists every approved finding (all pages). Rows can be selected to narrow the run; with none selected, all are the target.
   - **Execute** is available. It starts as a dry run that lists the commands. A live run needs the confirmation phrase and a reviewer name.
   - Commands run in order per finding. The result shows each command's exit code and output, and a summary.
   - Only approved findings run, and each one only once. Every live run is in the finding's audit trail.
3. **Architecture fit:**
   - Core: `app/core/execution/` (`models.py`, `service.py`) and the `CommandRunner` port in `interfaces.py`.
   - Provider: `app/providers/command_runner.py` (`SubprocessRunner`). API: `POST /remediation/execute` in `routes/remediation.py`. Dashboard: `views/scripts.py`, `ApiClient.execute`.
   - ADR 0004 records the change from generate-only.
4. **Interfaces:**
   - `ExecutionService.execute(ExecutionRequest) -> ExecutionReport`.
   - `CommandRunner.run(argv) -> CommandResult`.
   - `NewAuditEvent.action` widened from `FindingAction` to `str`, so `execute` and `execute_failed` share the audit trail. The DB column was already a string.
5. **Configuration:**
   - API: `execution.enabled`, `confirm_phrase`, `allowed_programs`, `timeout_s`, `output_max_chars`, `max_findings`.
   - Dashboard: `execute_confirm_phrase`, `execute_dry_run_default`, `timeout.execute_read_s`.
6. **Data:** no schema change. Audit entries with new action values.
7. **Failure modes:**

   | Failure | Handling |
   |---|---|
   | Not approved / not found / already executed | `skipped` with the reason; nothing runs |
   | Command cannot be generated (bad ID or region) | `failed` with the reason; nothing runs |
   | Program not allow-listed | `failed`; nothing runs |
   | CLI not installed, cannot start, timeout | That step has no exit code and an explanation; the finding is `failed` and audited |
   | Non-zero exit code | The finding stops at that step and is `failed` (audited); the other findings continue |
   | Live run without the phrase; execution disabled; too many IDs | 422 before anything runs |
8. **Security & privacy:** see ADR 0004 and [security.md](../security.md#command-execution-adr-0004). In short: approved only, once only, allow-list, no shell, timeouts, confirmation phrase, audit, output never logged.
9. **Performance:**
   - Sequential: O(findings × steps) command runs, each bounded by `timeout_s`.
   - The dashboard waits up to `timeout.execute_read_s`. Requests are capped at `max_findings`.
10. **Test plan:**
    - Unit (`test_execution.py`): order, stop on failure, other findings continue, cannot start, dry run, skips, generation failure, allow-list, confirmation and kill switch, plus `SubprocessRunner` with the Python interpreter (exit code, output tail, missing program, timeout, start failure).
    - API: dry run, a live run with a fake runner (audited, never repeated), validation.
    - Dashboard: dry-run default, phrase gating, selection, presenters, client.
    - No test ever starts `aws` or `az`.
11. **Risks & alternatives:**
    - See ADR 0004. A new `executed` status was rejected because existing databases have a CHECK constraint on `findings.status` and there is no migration tool.
    - The main risk is irreversible deletion on a live run; it is mitigated by the guards above.
12. **Docs impact:** this file, ADR 0004, AGENTS.md §16, `api.md`, `configuration.md`, `security.md`, `architecture.md`, `dashboard.md`, `CHANGELOG.md`, README.

## 2. Design
```
Scripts page ─► POST /remediation/execute {finding_ids, dry_run, confirm}
  ExecutionService: per finding ─► skip checks ─► generate plan (templates) ─► argv per runnable step (shlex)
     dry run ─► list
     live    ─► CommandRunner.run(argv) in order, stop at first failure ─► audit execute / execute_failed
```

## 3. Interfaces & API Endpoints
See [api.md](../api.md).

## 4. Configuration
See [configuration.md](../configuration.md#command-execution-execution-adr-0004).

## 5. Error Cases
See §1.7.

## 6. Tests
See §1.10.

## 7. Change History
| Date | Change |
|---|---|
| 2026-12-06 | Initial version. |
