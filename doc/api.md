# API Overview

The source of truth is the generated OpenAPI spec at `/docs` (Swagger) and `/openapi.json`.
Base path: `/api/v1`. Errors use an RFC 7807-style body: `type`, `title`, `status`, `detail`, `correlation_id`.

| Method | Path | Description | Feature doc |
|---|---|---|---|
| GET | `/api/v1/health` | Liveness: `{status, app, version, environment}`, no I/O | n/a |
