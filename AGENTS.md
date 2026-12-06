# AGENTS.md — Engineering Standards & Agent Operating Rules

> **Project:** Cloud Cost Optimizer & Remediation Engine
> **Audience:** Every contributor, human or AI agent, who touches this repository.
> **Status:** Mandatory. A change that breaks a rule here is not "done", whatever its tests say.

---

## 0. How to use this file

1. Read this whole file before your **first** change in a session.
2. Run the **Pre-Implementation Assessment** (§2) before you write any code.
3. Implement to the standards in §3–§12.
4. Update the docs in `doc/` (§13). This is required for every change.
5. Go through the **Definition of Done checklist** (§15) and record the result in the PR or the turn summary.
6. Append the user's prompt to `prompts.md` and report the elapsed time (§16).

---

## 1. Approved Architecture

Source of truth: the brief in [ARCHITECTURE.md](ARCHITECTURE.md). The detailed design is in [doc/architecture.md](doc/architecture.md) and the ADRs. Dependencies point **inward only**:

```
dashboard/ (Streamlit) ──HTTP──► app/api ──► app/core (services ► ingestion · rules · remediation)
                                                 ▲            uses Protocols from app/core/interfaces.py
                                  app/db (ORM + repositories implementing core Protocols)
```

| Layer | Responsibility | Must NOT |
|---|---|---|
| `app/core/` | Domain records and enums, `Protocol` interfaces, errors, and pure logic (normalizers, rules, remediation templates, services) | Import FastAPI, SQLAlchemy, Streamlit or any other framework. Depend on `app/db` or `app/api`. |
| `app/db/` | SQLAlchemy engine and session, ORM models, repositories that implement core Protocols | Contain business rules. Leak ORM models into `app/core`. |
| `app/schemas/` | Pydantic request and response DTOs (validation at the boundary) | Contain logic |
| `app/api/` | HTTP transport: routes, dependencies, middleware, mapping errors to RFC 7807 | Contain business logic |
| `app/config/` | Typed settings (pydantic-settings + `config/defaults.yaml`) and logging setup | Hold business logic |
| `app/bootstrap.py` | **Composition root.** The only place concrete classes are constructed and registries are filled. | |
| `dashboard/` | UI that talks to the API **only** | Import anything from `app/` |
| `scripts/` | Dev tooling (sample generator, elapsed time) | Be imported by `app/` |

**Composition root:** dependencies are wired in `app/bootstrap.py` and reach routes through FastAPI dependencies. No module creates its own collaborators.

A change to this architecture needs an **ADR** in `doc/adr/NNNN-title.md` *before* the code is written.

---

## 2. Mandatory Pre-Implementation Assessment

No code is written until this assessment exists. Add it to the feature doc (`doc/features/<feature>.md`, section "Assessment") and summarise it in the turn or PR.

| # | Question | Output |
|---|---|---|
| 1 | **Problem & scope.** What is being built? What is explicitly out of scope? | 2–5 bullet points |
| 2 | **Acceptance criteria.** How do we know it works? | A testable list |
| 3 | **Architecture fit.** Which layers and modules change? Does it follow §1? Is an ADR needed? | A list of files and modules |
| 4 | **Interfaces.** Which new or changed `Protocol`s, DTOs and API contracts? Is the change backward compatible? | Signatures |
| 5 | **Configuration.** Which new settings? What are their defaults? Where are they documented? | A list of keys |
| 6 | **Data.** Schema or migration changes? Data volume? | A note |
| 7 | **Failure modes.** What can fail (network, timeouts, invalid input, partial failure)? How is each one handled? | A table |
| 8 | **Security & privacy.** Secrets, PII, authorisation, injection, destructive actions | A note |
| 9 | **Performance.** Expected Big-O, input sizes, N+1 risks, pagination | A note |
| 10 | **Test plan.** Unit, integration and contract tests, with the fixtures they need | A list |
| 11 | **Risks & alternatives.** At least one alternative that was considered and why it was rejected | A note |
| 12 | **Docs impact.** Which `doc/` files change | A list |

If any answer is "unknown", resolve it or ask the user. Do not guess silently.

---

## 3. Design Principles

### 3.1 SOLID (non-negotiable)
- **S — Single Responsibility:** a class has exactly one reason to change. An analyzer analyses, a repository persists, a router translates HTTP.
- **O — Open/Closed:** add behaviour by **adding a class and registering it**, not by editing existing branching code. A new cost rule means a new `Analyzer` subclass plus a registry entry.
- **L — Liskov Substitution:** every implementation of an interface must be usable wherever that interface is expected, with no `isinstance` checks downstream.
- **I — Interface Segregation:** keep interfaces small and focused (`ResourceReader`, `CostReader`, `Remediator`) rather than one fat `CloudService`.
- **D — Dependency Inversion:** high-level code depends on abstractions (`Protocol`/`ABC`). Concrete classes are injected through constructors and never created inside business logic.

### 3.2 No GOD classes
Treat any of these as a hard warning sign that needs a refactor before merge:
- A class over **~200 lines** or with more than **~10 public methods**
- A constructor taking more than **5 dependencies**
- A class whose name ends in `Manager`, `Helper`, `Util` or `Handler` and does unrelated things
- One module that knows about both HTTP and SQL, or both a provider and the UI

Functions should stay under about **40 lines** with cyclomatic complexity ≤ **10** (checked with `ruff`'s `C901`).

### 3.3 Modularity, extensibility and interface-based programming
- Every extension point is a **`typing.Protocol` in `app/core/interfaces.py`** (or next to its domain types): `Normalizer`, `RecordReader`, `Rule`, `EvidenceStrategy`, `RemediationGenerator`, repository ports and `Clock`.
- Implementations are discovered through a **registry** (a dict keyed by type or name, populated at bootstrap or by entry points), never through `if provider == "aws"`.
- Prefer **composition over inheritance**, and keep inheritance shallow (≤ 2 levels).
- Modules expose a small public API through `__init__.py` and `__all__`. Everything else is private (`_name`).

### 3.4 Avoid unnecessary if/else and switch
Replace branching on type or kind with:
- **Polymorphism or the Strategy pattern**, where each kind is its own class
- A **dispatch map**: `HANDLERS: dict[ResourceType, Remediator]` followed by `HANDLERS[kind].apply(x)`
- **Guard clauses** and early returns instead of nested `else` blocks
- **Data-driven rules**, where thresholds and rule parameters live in configuration rather than in conditionals
- `match` statements are allowed only for **structural destructuring**, not as a stand-in for polymorphism.

Nesting depth must not exceed **3**.

### 3.5 Other core practices
- **DRY:** factor shared logic into one place. Prefer duplicating code over introducing the *wrong* abstraction, but never copy-paste three or more times.
- **KISS / YAGNI:** build what the MVP needs, no more.
- **Immutability:** domain value objects are `@dataclass(frozen=True)` or Pydantic models with `frozen=True`.
- **Pure core, impure shell:** rules and normalizers are pure functions of their input, and side effects live at the edges.
- **Idempotency:** remediation actions and ingestion jobs must be safe to re-run.

---

## 4. Configuration: Nothing Hardcoded

**Rule:** no business value, threshold, timeline, URL, credential, file path, limit, timeout or retry count is written as a literal in the code. **System timelines (schedules, look-back windows, retention periods, snapshot age, idle duration, TTLs) are configuration, not constants.**

- Use a single typed settings object, `app/config/settings.py`, built on **`pydantic-settings`** and loaded from (highest priority first):
  1. Environment variables: top-level keys by plain name (`DATABASE_URL`, as the brief requires), nested keys with `__` (`LOGGING__LEVEL`)
  2. A `.env` file (git-ignored)
  3. `config/defaults.yaml`: committed, documented defaults. The path can be overridden with `APP_CONFIG_FILE`. Settings fields carry **no defaults in code**.
- Keep settings grouped by concern as nested models, for example `logging`, `http`, `ingestion`, `rules.<rule_id>`, `remediation`.
- Rule thresholds belong in configuration, for example `rules.idle_vm.cpu_threshold_pct` and `rules.old_snapshot.max_age_days`.
- Settings are **validated at startup**, and the app fails fast with a clear message if any are invalid.
- Settings are **injected**, never read from `os.environ` deep in the code.
- Every key is documented in `doc/configuration.md` with its type, default and description.
- `.env.example` is committed and kept in sync with the settings. It never contains real secrets.
- Only real invariants may be constants, such as enum members and mathematical constants, and they need a comment explaining why.

---

## 5. Naming Conventions & Type Hints

| Item | Convention | Example |
|---|---|---|
| Modules and packages | `snake_case` | `idle_vm_analyzer.py` |
| Classes | `PascalCase`, nouns | `IdleVmAnalyzer` |
| Interfaces | `PascalCase` role name, no `I` prefix | `Normalizer`, `RemediationGenerator` |
| Functions and methods | `snake_case`, verbs | `estimate_monthly_savings()` |
| Variables | `snake_case`, descriptive, no 1-letter names except loop indices | `unattached_volumes` |
| Constants (true invariants only) | `UPPER_SNAKE_CASE` | `BYTES_PER_GB` |
| Private | Leading `_` | `_build_query()` |
| Booleans | `is_`/`has_`/`should_` prefix | `is_dry_run` |
| API paths | Plural nouns, kebab-case, versioned | `/api/v1/recommendations` |
| DB tables | Plural `snake_case` | `cost_records` |

**Type hints**
- Every function, method, argument and return value is fully typed, including `-> None`.
- Use modern syntax: `list[str]`, `X | None`, `collections.abc` types.
- Avoid `Any`. If it is unavoidable, add a `# reason:` comment.
- Run `mypy --strict` clean on `app/` and `scripts/` (configured in `pyproject.toml`).
- Money uses **`Decimal`**, never `float`. Times are **timezone-aware UTC `datetime`** values.

**Docstrings:** Google style on every public module, class and function, covering purpose, args, returns and the exceptions raised.

---

## 6. Error Handling

### 6.1 Exception hierarchy (in `app/core/errors.py`)
```
CCOError                      # base for all application errors
├── ConfigurationError
├── ValidationError           # bad input (→ 422 / 400)
├── NotFoundError             # (→ 404)
├── ConflictError             # invalid state transition (→ 409)
├── ProviderError             # upstream cloud failure (→ 502)
│   └── ProviderTimeoutError  # (→ 504)
├── RemediationError
└── PersistenceError
```

### 6.2 Rules
- **Handle exceptions at the correct layer:**
  - *Infrastructure* (providers, repositories) catches library exceptions (`botocore`, `SQLAlchemyError`, `httpx`) and **re-raises them as domain errors** with `raise ... from exc`. The original cause is always chained.
  - *Services* handle errors they can **recover** from (retry, fallback, partial-success aggregation) and let everything else propagate.
  - *API* has **one** global exception handler that maps `CCOError` subclasses to HTTP responses through a dispatch map (not if/else), returning an RFC 7807-style body (`type`, `title`, `status`, `detail`, `correlation_id`).
  - *Dashboard* shows a friendly message and never a stack trace.
- **Never** use bare `except:` or `except Exception: pass`. If you catch broadly, it must be at a boundary, and it must log and re-raise or translate the error.
- **Never** swallow an exception silently. Every `except` block must log, re-raise, translate or recover, and say which in a comment if that isn't obvious.
- Don't use exceptions for normal control flow.
- Batch operations collect errors **per item** (one bad resource does not abort the whole analysis) and report them in the result.
- Every public function documents the exceptions it raises in its docstring.

---

## 7. Logging (Structured)

- Use **`structlog`**, configured once in `app/config/logging.py` (stdlib loggers are routed through it). Get loggers with `get_logger(__name__)` and never use `print()`.
- Output is **JSON** in non-dev environments and pretty console output in dev. Both are configuration.
- Every log line carries: `timestamp` (UTC, ISO-8601), `level`, `logger`, `event`, `correlation_id`, plus relevant context keys such as `resource_id`, `analyzer` and `duration_ms`.
- A `correlation_id` is generated or accepted by API middleware (`X-Request-ID`), bound through `contextvars`, and passed on to outbound calls.
- Use the right level:
  - `DEBUG` for diagnostic detail
  - `INFO` for business events (analysis started or finished, remediation applied)
  - `WARNING` for recoverable anomalies such as a retry
  - `ERROR` for a failed operation, logged with `exc_info`
  - `CRITICAL` when the service is unusable
- Every class and every important function logs entry or exit of key operations at the right level, and **every caught exception is logged once**, at the layer that handles it. No log-and-rethrow at every layer.
- Log **events with fields**, not interpolated strings: `log.info("analysis_completed", findings=12, duration_ms=340)`.

### 7.1 Sensitive information (never logged)
- Credentials, access keys, secret keys, tokens, passwords, session cookies and `Authorization` headers
- Full connection strings
- PII (emails, names) and the full content of request or response bodies
- A **redaction processor** masks known sensitive keys (`password`, `secret`, `token`, `key`, `authorization`, …). The list of keys is configuration.
- Secrets are typed as `pydantic.SecretStr` so they don't leak in `repr` or logs.

---

## 8. Input Validation

- Every API input (path, query, body and headers) is validated with **Pydantic models** that have explicit constraints (`Field(gt=0, le=...)`, `constr`, enums, regex patterns). Don't use raw `dict`s.
- Validate at the **boundary** and trust validated types inside. Domain constructors still enforce invariants.
- Pagination is mandatory on list endpoints, with a `limit` cap set in configuration.
- Settings are validated at startup (§4). Data from providers is validated or normalised into domain models before use.
- Reject unknown fields on write models (`model_config = ConfigDict(extra="forbid")`).

---

## 9. Security

- **Secrets** come only from the environment or a secret manager, and are never committed. Commit `.env.example`, keep `.env` in `.gitignore`, and add a secret-scanning pre-commit hook (`detect-secrets` / `gitleaks`).
- **SQL:** use the ORM or bound parameters only. String-formatted SQL is not allowed.
- **Destructive remediation:** dry-run is **on by default** (configuration). Applying a remediation requires the recommendation to be `APPROVED`. Every action is written to an immutable **audit trail** (who, what, when, before and after).
- **Least privilege:** document the minimum cloud IAM permissions in `doc/security.md`. Read-only credentials are enough for analysis.
- **API:** authenticate with an API key or token (configuration), allow only configured CORS origins, add rate limiting where it applies, and never expose stack traces.
- **Dependencies:** pin versions and run `pip-audit` and `bandit` in CI or the pre-commit hook.
- **Deserialization:** never `pickle` or `eval` untrusted data. Load YAML with `yaml.safe_load` only.
- **Files and paths:** validate and normalise paths, and do not allow traversal.
- Follow the **OWASP API Security Top 10** when designing endpoints.

---

## 10. Resource Management

- Release every resource (DB sessions, HTTP clients, file handles, boto3 clients) through **context managers** (`with`/`async with`) or FastAPI `yield` dependencies.
- Create a DB session **per request or unit of work**. It commits on success, rolls back on error, and always closes.
- Long-lived clients (HTTP connection pools, the engine) are created once at startup and disposed of in the app **lifespan** shutdown hook.
- Don't make module-level mutable global state. Use the dependency container.
- Background jobs must be cancellable and shut down gracefully.

---

## 11. Timeouts, Retries & Resilience

- **Every** outbound call (cloud SDK, HTTP or DB) has an explicit **timeout** set in configuration (connect and read).
- **Retries** use **`tenacity`** with exponential backoff and jitter. Max attempts, backoff base and cap are configuration. Retry only **transient** errors (timeouts, 429, 5xx, throttling) and never 4xx validation errors.
- Retried operations must be **idempotent**.
- Add a circuit breaker or fallback for providers where it applies. Partial provider failure leads to partial results with errors reported, not a crash.
- Log every retry at `WARNING` with the attempt number and the delay.

---

## 12. Performance & Algorithm Complexity

- State the expected **Big-O** of any non-trivial algorithm in its docstring when it is worse than O(n).
- Avoid O(n²) joins over resources. Index with `dict`/`set` lookups instead.
- Avoid **N+1 queries**: use eager loading or batch queries.
- List endpoints are paginated. Large ingestions are streamed or chunked (chunk size is configuration).
- Add DB indexes for every frequent filter column (`resource_id`, `status`, `created_at`).
- Profile before optimising, and record any meaningful findings in the feature doc.

---

## 13. Documentation: the `doc/` folder (always current)

```
doc/
├── README.md              # index of all docs
├── architecture.md        # layers, diagrams, data flow
├── configuration.md       # every config key: type, default, description
├── api.md                 # endpoints overview (OpenAPI is the source of truth at /docs)
├── security.md            # threat notes, IAM permissions, secrets handling
├── features/
│   ├── _TEMPLATE.md       # copy for each new feature
│   └── <feature>.md       # one file per feature
├── adr/
│   └── NNNN-<title>.md    # architecture decision records
└── CHANGELOG.md           # Keep-a-Changelog format
```

- **Every** feature has a `doc/features/<feature>.md` containing its Assessment (§2), design, interfaces, configuration keys, API endpoints, error cases, test strategy and a change history.
- **Every** change that alters behaviour, configuration, the API or the schema updates the matching docs **in the same change**, plus `CHANGELOG.md`. Out-of-date docs count as a bug.
- The README at the repo root covers quick start, run, test and links into `doc/`.

---

## 14. Testing & Tooling

- **pytest** with this layout: `tests/unit`, `tests/integration`, `tests/api`. Aim for **≥ 80 %** coverage on `app/core` (`python -m uv run pytest --cov`).
- Every analyzer and remediator has unit tests covering the happy path, edge cases and the failure path.
- Integration tests use an isolated SQLite DB (temp file) and the generated files in `sample_data/` (see `expected_findings.json`).
- Tests are deterministic: time is injected through a `Clock` interface and there are no real network calls.
- Every bug fix gets a regression test.
- **Tooling** (configured in `pyproject.toml`, all run through uv): `uv run ruff check .`, `uv run ruff format`, `uv run mypy app scripts`, `uv run pytest --cov`, `uv run bandit -c pyproject.toml -r app scripts`, `uv run pip-audit`. Secret scanning (`detect-secrets`) is recommended for CI.
- Commits use the Conventional Commits format (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`).

---

## 15. Definition of Done: Review Checklist

Copy this into every PR or turn summary and tick each item honestly.

**Architecture & design**
- [ ] Pre-implementation assessment completed and recorded (§2).
- [ ] Code follows the approved architecture and layer rules (§1). An ADR was added if the architecture changed.
- [ ] SOLID principles followed, with no GOD classes (size and complexity limits met).
- [ ] Interface-based design: new extension points are `Protocol`/`ABC` and are injected.
- [ ] No unnecessary if/else or switch chains. Polymorphism or dispatch maps are used instead.
- [ ] No unnecessary code duplication.

**Code quality**
- [ ] Naming conventions and type hints are followed. `mypy` and `ruff` are clean.
- [ ] Public APIs have docstrings that include the exceptions they raise.
- [ ] Nothing is hardcoded. All values, timelines, thresholds, timeouts and limits are in configuration and documented.
- [ ] Money is `Decimal` and times are UTC-aware.

**Reliability**
- [ ] Exceptions are handled at the correct layer, translated to domain errors, and chained with `from`.
- [ ] Appropriate structured logging is implemented, with a correlation ID and the right levels.
- [ ] Sensitive information is not logged, and the redaction processor is in place.
- [ ] Input validation is implemented (Pydantic, constraints, `extra="forbid"`).
- [ ] Resources are released correctly (context managers, lifespan cleanup).
- [ ] Timeouts and retries are implemented wherever applicable, and retried operations are idempotent.
- [ ] Partial failures are handled gracefully.

**Security & performance**
- [ ] Security vulnerabilities are addressed (`bandit`/`pip-audit` clean, no secrets, parameterised SQL, authorisation, dry-run default for destructive actions).
- [ ] Algorithm complexity is reviewed, with no N+1 queries or avoidable O(n²) work, and lists paginated.

**Verification & docs**
- [ ] Unit, integration and API tests were added or updated and pass. Coverage target is met.
- [ ] The `doc/` feature doc, `configuration.md`, `api.md` and `CHANGELOG.md` are updated.
- [ ] `.env.example` is in sync with the settings.
- [ ] The prompt was logged in `prompts.md` and the elapsed time reported (§16).

---

## 16. Agent Session Rules (this assignment)

- **No manual edits by the user.** The agent writes all code, configuration, docs and fixes.
- **Audit log:** after every turn, append the user's exact prompt to `prompts.md` under `## Turn N — Elapsed: Xh YYm`.
- **Time check:** the timer start is stored in `.timer_start` (UTC). End every response with **Elapsed Time**, computed from that file and never estimated. The MVP target is 4–6 h and the hard cap is 16 h.
- When a decision belongs to the user (scope, cost, credentials, destructive operations), ask instead of assuming.
- Never commit secrets. Remediation commands run only for **approved** findings, on an explicit, confirmed request, and are audited (ADR 0004, which replaces the generate-only rule of ADR 0002). Tests never run real cloud commands.
