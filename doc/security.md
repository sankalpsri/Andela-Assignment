# Security

- Secrets come only from env or `.env` (git-ignored) and are typed as `SecretStr`. They are never logged.
- Remediation runs **dry-run by default**. Applying requires an `APPROVED` recommendation, and every action is audited.
- Parameterised SQL only (ORM). `yaml.safe_load` only.
- Scans: `bandit`, `pip-audit`, `detect-secrets`.

## Minimum cloud permissions
_To be documented when the AWS provider is implemented. Analysis needs read-only access._

## Threat notes
_Add threat notes per feature._
