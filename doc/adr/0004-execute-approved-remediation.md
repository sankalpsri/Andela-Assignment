# ADR 0004: Execute approved remediation commands from the API

| Field | Value |
|---|---|
| Status | Accepted (2026-12-06) |
| Supersedes | ADR 0002 "generate-only" for **approved findings run on request**; AGENTS.md §16 updated to match |

## Context
Remediation was generate-only: the app produced commands and scripts, and a person ran them outside the app. The user asked for an **Execute** button on the Scripts page that runs the commands of approved findings. When asked to choose between a dry-run-first design, live execution, and simulation only, the user chose **live execution**.

## Decision
1. `POST /api/v1/remediation/execute` runs the generated CLI commands of the requested findings **on the API host**, using that host's own `aws` / `az` CLI login. The app never stores cloud credentials.
2. Safety rules, enforced in `ExecutionService` (core):
   - **Approved findings only.** Any other status is skipped.
   - **Once per finding.** A finding with a successful `execute` audit entry is skipped. A failed run (`execute_failed`) may be retried.
   - **Allow-listed programs only** (`execution.allowed_programs`, default `aws`, `az`).
   - **No shell.** Each command is split with `shlex` into an argv list and started by `subprocess.run(shell=False)` with a per-command timeout (`execution.timeout_s`). Values come from the templates' validated resource IDs and regions and are shell-quoted (ADR 0002).
   - **Commented-out steps never run** (e.g. VM terminate/delete, R4b).
   - **Steps run in order.** The first failing step stops that finding; the other findings continue.
   - **Live runs need a confirmation phrase** (`execution.confirm_phrase`, typed by the user) and a named actor (`X-Actor`).
   - **Dry run** (`dry_run: true`) lists the commands and runs nothing. The dashboard starts in dry-run mode.
   - **Audit.** Every live run appends an audit entry to the finding (`execute` or `execute_failed`, actor, summary). Command output is returned to the caller and never logged.
   - **Kill switch:** `EXECUTION__ENABLED=false` refuses every run.
3. A finding's status stays `approved` after execution. Its audit trail shows that it ran. Adding an `executed` status would change the `findings.status` CHECK constraint of existing databases, and there is no migration tool yet.
4. Exported scripts and the remediation plan endpoint are unchanged.

## Consequences
- New core port `CommandRunner` and adapter `SubprocessRunner` (`app/providers/command_runner.py`). Tests use a fake runner; the test suite never starts `aws` or `az`.
- The API host needs the CLIs installed and logged in with the write permissions listed in `security.md`, scoped to the cleanup.
- Executed findings still count in approved savings until they are re-analysed (a deleted resource stops being billed, so it drops out of new analysis data).

## Rejected alternatives
- **Dry-run by default with a separate live switch in configuration:** offered; the user chose live execution. The dashboard still preselects dry run, and a live run needs the typed phrase.
- **Simulation only:** would not meet the request.
- **Cloud SDK calls (boto3, Azure SDK) instead of the CLI:** the generated SDK snippets are illustrative, not runnable as-is. The CLI commands are the reviewed artefact users see.
