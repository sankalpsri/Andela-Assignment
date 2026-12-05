# Security

- Secrets come only from env or `.env` (git-ignored) and are typed as `SecretStr`. They are never logged.
- Remediation runs **dry-run by default**. Applying requires an `APPROVED` recommendation, and every action is audited.
- Parameterised SQL only (ORM). `yaml.safe_load` only.
- Scans: `bandit`, `pip-audit`, `detect-secrets`.

## API
- **API key:** `SECURITY__API_KEY` (a `SecretStr`) protects every `/api/v1` route except `/health`, checked in constant time. Startup fails without a key unless `ENVIRONMENT` is in `SECURITY__ANONYMOUS_ENVIRONMENTS` (default `dev`, `test`). 401 responses never echo the key.
- **Audit trail:** each approve, ignore or reopen writes an append-only row with actor, action, note, time and the status before and after. There is no API to change or delete audit rows.
- **PII:** the actor (`X-Actor`) may be a name or an email. It is stored in the audit trail and returned by the API, but never logged; logs carry finding id, action and statuses only. The actor is validated against `HTTP__ACTOR_PATTERN` (no control characters, so no log or header injection).
- **Concurrency:** status changes use a conditional `UPDATE … WHERE status IN (allowed)`, so two reviewers cannot both move the same finding.

## Minimum cloud permissions
_To be documented when the AWS provider is implemented. Analysis needs read-only access._

## Threat notes
_Add threat notes per feature._
