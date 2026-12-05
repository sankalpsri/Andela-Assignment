# Configuration Reference

Values are loaded in this priority order: environment variables (`CCO_` prefix, `__` for nesting), then `.env`, then `config/defaults.yaml`.
Nothing is hardcoded in the code (see [AGENTS.md §4](../AGENTS.md#4-configuration-nothing-hardcoded)).

| Key | Type | Default | Description |
|---|---|---|---|
| `APP_NAME` | str | `Cloud Cost Optimizer & Remediation Engine` | Title shown in OpenAPI and `/health` |
| `APP_VERSION` | str | `0.1.0` | Reported version |
| `ENVIRONMENT` | str | `dev` | Deployment environment label |
| `API_V1_PREFIX` | str | `/api/v1` | Prefix for all versioned routes |
| `DATABASE_URL` | str | `sqlite:///./data/app.db` | SQLAlchemy URL. For Postgres, set `postgresql+psycopg://user:pass@host:5432/db` and install the driver with `uv sync --extra postgres`. No code changes. Never logged. |
| `DATABASE_ECHO` | bool | `false` | Log SQL statements (debug only) |
| `DATABASE_POOL_PRE_PING` | bool | `true` | Check pooled connections before use |
| `SQLITE_JOURNAL_MODE` | `WAL`\|`DELETE`\|`TRUNCATE`\|`MEMORY` | `WAL` | SQLite journal mode (ignored on other backends) |

## Dependencies
`pyproject.toml` and `uv.lock` (managed with uv) are the source of truth. The pinned `requirements*.txt` files are generated, not hand-edited:
```
python -m uv export --format requirements-txt --no-hashes --no-dev --no-emit-project -o requirements.txt
python -m uv export --format requirements-txt --no-hashes --no-emit-project -o requirements-dev.txt
```

_Keep this table and `.env.example` in sync with `config/settings.py`._
