# Feature: Data Model (persistence layer)

| Field | Value |
|---|---|
| Status | Done |
| Owner | Claude (Lead Architect session) |
| Last updated | 2026-12-05 |

## 1. Pre-Implementation Assessment (AGENTS.md §2)
1. **Problem & scope:** persist the six entities from the brief (ARCHITECTURE.md, "## 4. Data model") using SQLAlchemy 2 in `app/db/`, with matching Pydantic schemas in `app/schemas/`. Tables are created on startup. **Out of scope:** repositories, services and API routes for these tables (later milestones), and Alembic migrations.
2. **Acceptance criteria:**
   - One row per table can be inserted and read back on a temporary SQLite DB.
   - Enums are used for `kind`, `confidence` and `status`.
   - `DATABASE_URL` comes from settings.
   - The DDL compiles for PostgreSQL without code changes.
   - pytest passes.
3. **Architecture fit:**
   - `app/core/enums.py`, `app/core/errors.py`, `app/core/time.py`: pure Python, no SQLAlchemy.
   - `app/db/{base,types,models,database}.py`: the persistence layer.
   - `app/schemas/*.py`: API DTOs.
   - `app/api/main.py`: the lifespan hook creates the tables and disposes of the engine.
4. **Interfaces:** `Database` (`session_scope()`, `create_schema()`, `dispose()`), ORM models, and `*Create`/`*Read` Pydantic schemas.
5. **Configuration:** `DATABASE_URL` (existing), `DATABASE_ECHO`, `DATABASE_POOL_PRE_PING`, `SQLITE_JOURNAL_MODE`.
6. **Data:** the six tables plus the columns already approved in PROJECT_PLAN §3: `file_sha256`, `rejected_rows`, usage quantity and unit, account, tags, R6 natural key, finding timestamps and region, R12 `actor`.
7. **Failure modes:**

   | Failure | Handling |
   |---|---|
   | Any SQLAlchemy error inside a unit of work | Roll back, log, raise `PersistenceError` with the cause chained |
   | Naive (non-UTC-aware) datetime written | Rejected by the `UTCDateTime` type, then surfaces as `PersistenceError` |
   | SQLite file directory missing | Created on engine build |
   | Invalid enum value | DB CHECK constraint, plus Pydantic validation at the API boundary |
8. **Security:** ORM only, so no string SQL. The DB URL may contain a password, so it is never logged: only the backend name is logged.
9. **Performance:**
   - Indexes on `line_items(resource_id)`, `line_items(upload_id)`, `findings(status)`, `findings(rule_id)` and `audit_events(finding_id)`.
   - The natural-key unique index supports upserts.
10. **Test plan:**
    - Integration test: a temp SQLite DB, one row in each table, read back and validated through the Pydantic `Read` schemas, checking `Decimal` precision and UTC awareness.
    - Unit test: the PostgreSQL DDL compiles.
    - Unit test: `session_scope` translates errors.
11. **Risks & alternatives:**
    - Native PG enums were rejected in favour of portable VARCHAR plus CHECK, because PG enum types are awkward to migrate.
    - Storing money as `float` was rejected; see §2.
12. **Docs impact:** this file, `configuration.md`, `architecture.md`, `CHANGELOG.md`.

## 2. Design decisions (and deviations from the brief)
| # | Decision | Why |
|---|---|---|
| D1 | The prompt said "section 3", but the data model is in **section 4** of ARCHITECTURE.md. | Section 4 is what was implemented. |
| D2 | Columns added to the brief, all already approved in PROJECT_PLAN §3 and risks R6/R12:<br>- `uploads.file_sha256`, `rejected_rows`<br>- `line_items.usage_quantity`, `usage_unit`, `account_id`, `tags`<br>- `findings.resource_type`, `region`, `created_at`, `updated_at`<br>- `audit_events.actor` | Needed by ingestion, the rules and the audit trail. |
| D3 | `inventory` and `metrics` have **no `id`** in the brief, so their primary key is the composite **(provider, resource_id)**. An `upload_id` foreign key records which upload last provided the row. | This matches the brief's columns and makes "latest upload wins" a primary-key upsert. |
| D4 | **`provider` is also an enum** (`aws`, `azure`), although the brief only asked for enums on kind, confidence and status. | It stops typos from creating a phantom third provider. A new cloud is one enum member. |
| D5 | `audit_events.action` stays a **string**, as in the brief. | The finding-workflow milestone will set its values from the status-transition map. |
| D6 | Enums are stored as **VARCHAR with a CHECK constraint** (`native_enum=False`), using their lowercase values. | Works the same on SQLite and Postgres, and needs no `CREATE TYPE` migrations. |
| D7 | **Money** (`billed_cost`, `est_monthly_savings`, `usage_quantity`) is `NUMERIC(20,10)`, returned as `Decimal`. SQLite has no decimal type, so a SQLite-only variant binds Decimals as text into a NUMERIC-affinity column and quantizes on read. | No float rounding warnings, and SQL comparisons stay numeric. CUR costs have up to 10 decimal places. |
| D8 | **Datetimes** use a `UTCDateTime` type. It rejects naive datetimes, stores UTC, and always returns timezone-aware UTC (SQLite drops the offset). | AGENTS.md §5 requires UTC-aware times. |
| D9 | `tags` and `evidence` are `JSON`, with a `JSONB` variant on Postgres. | Portable, and indexable on PG. |
| D10 | Backend-specific setup (SQLite `check_same_thread`, `PRAGMA foreign_keys=ON`, journal mode, creating the DB directory) is selected through a **dialect profile map**, not if/else. | Postgres needs no code change. Only the driver extra is needed: `uv sync --extra postgres` (psycopg). |
| D11 | Tables are created with `metadata.create_all` in the FastAPI **lifespan** hook. | Alembic is deferred, as in PROJECT_PLAN §6. |
| D12 | Constraint and index names follow a **naming convention** on the metadata. | Gives deterministic names on both backends and is ready for Alembic. |
| D14 | **`findings.currency`** (2026-12-06, M4, R10). | Savings of different currencies are never added together in the summary. |
| D15 | **`audit_events.from_status` and `to_status`** (2026-12-06, M4). | AGENTS.md §9 requires before and after on every audited action. |
| D13 | **`uploads.provider` is optional** (2026-12-05, milestone review C2). It is NULL for mixed-provider inventory and metrics files, whose provider is read per row. `UploadCreate` still requires it for `billing` (`PROVIDER_REQUIRED_KINDS`). | `metrics.csv` mixes AWS and Azure rows |

## 3. Interfaces
- `app.db.database.Database(settings)`:
  - `.create_schema()`
  - `.session_scope()`: a context manager that commits on success, rolls back and raises `PersistenceError` on failure, and always closes.
  - `.dispose()`
- ORM models in `app.db.models`: `Upload`, `LineItem`, `InventoryItem`, `Metric`, `Finding`, `AuditEvent`.
- Schemas in `app.schemas.*`: a `<Entity>Create` model (`extra="forbid"`, with constraints) and a `<Entity>Read` model (`from_attributes=True`) for each entity.

## 4. Configuration
See [configuration.md](../configuration.md): `DATABASE_URL`, `DATABASE_ECHO`, `DATABASE_POOL_PRE_PING`, `SQLITE_JOURNAL_MODE`.

## 5. Error Cases
All database errors leave the layer as `app.core.errors.PersistenceError`, with the original exception chained.

## 6. Tests
- `tests/integration/test_data_model.py`: round trip on every table, `Decimal` precision, UTC datetimes, error translation.
- `tests/unit/test_postgres_ddl.py`: DDL compiles for PostgreSQL.

## 7. Change History
| Date | Change |
|---|---|
| 2026-12-05 | Initial data model (M1). |
| 2026-12-05 | `uploads.provider` optional for mixed-provider files (C2). |
| 2026-12-06 | New table `rule_overrides` (rule customization, created automatically). `audit_events.action` also holds `execute` / `execute_failed` (ADR 0004). |
| 2026-12-06 | `findings.currency`, `audit_events.from_status` / `to_status` (M4). No migrations yet (D11): recreate an existing database file. |
