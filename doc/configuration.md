# Configuration Reference

Sources, highest priority first:
1. Environment variables. Top-level keys use their plain name (`DATABASE_URL`). Nested keys use `__` (`LOGGING__LEVEL=DEBUG`).
2. `.env` (git-ignored; copy `.env.example`).
3. `config/defaults.yaml`, the committed documented defaults. Set `APP_CONFIG_FILE` to use another file.

Settings fields have **no defaults in code**. A missing or invalid value stops startup with a validation error. Nothing is hardcoded (see [AGENTS.md §4](../AGENTS.md#4-configuration-nothing-hardcoded)).

| Key (env name) | Type | Default | Description |
|---|---|---|---|
| `APP_CONFIG_FILE` | path | `config/defaults.yaml` | Location of the YAML defaults (environment only) |
| `APP_NAME` | str | `Cloud Cost Optimizer & Remediation Engine` | Title in OpenAPI and `/health` |
| `APP_VERSION` | str | `0.1.0` | Reported version |
| `ENVIRONMENT` | str | `dev` | Deployment environment label |
| `API_V1_PREFIX` | str | `/api/v1` | Prefix for all versioned routes |
| `DATABASE_URL` | str | `sqlite:///./data/app.db` | SQLAlchemy URL. For Postgres, set `postgresql+psycopg://user:pass@host:5432/db` and run `uv sync --extra postgres`. No code changes. Never logged. |
| `DATABASE_ECHO` | bool | `false` | Log SQL statements (debug only) |
| `DATABASE_POOL_PRE_PING` | bool | `true` | Check pooled connections before use |
| `SQLITE_JOURNAL_MODE` | `WAL`\|`DELETE`\|`TRUNCATE`\|`MEMORY` | `WAL` | SQLite journal mode (ignored on other backends) |
| `LOGGING__LEVEL` | `DEBUG`…`CRITICAL` | `INFO` | Root log level |
| `LOGGING__FORMAT` | `json`\|`console` | `json` | JSON for machines; console for local development |
| `LOGGING__REDACT_KEYS` | list[str] (JSON in env) | `password`, `secret`, `token`, `api_key`, `authorization`, `database_url`, … | Key fragments whose values are masked in every log line |
| `LOGGING__REDACTION_MASK` | str | `***` | Replacement text |
| `HTTP__CORRELATION_ID_HEADER` | str | `X-Request-ID` | Header read and echoed for request tracing |
| `HTTP__CORRELATION_ID_PATTERN` | regex | `^[A-Za-z0-9._-]{1,128}$` | Inbound IDs that don't match are replaced (prevents log injection) |

## Dependencies
`pyproject.toml` and `uv.lock` (managed with uv) are the source of truth. The pinned `requirements*.txt` files are generated, not hand-edited:
```
python -m uv export --format requirements-txt --no-hashes --no-dev --no-emit-project -o requirements.txt
python -m uv export --format requirements-txt --no-hashes --no-emit-project -o requirements-dev.txt
```

## Sample data generator
Configured separately in `config/sample_data.yaml`. See [features/sample-data.md](features/sample-data.md).
