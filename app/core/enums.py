"""Domain enumerations shared by persistence, schemas and (later) rules.

Values are lowercase strings: they are what is stored in the database and exposed in the API.
"""

from enum import StrEnum


class Provider(StrEnum):
    """Supported cloud providers."""

    AWS = "aws"
    AZURE = "azure"


class UploadKind(StrEnum):
    """What an uploaded file contains."""

    BILLING = "billing"
    INVENTORY = "inventory"
    METRICS = "metrics"


# Upload kinds whose files belong to exactly one provider. Inventory and metrics files may mix
# providers; their provider is read per row (milestone review C2, ADR 0002).
PROVIDER_REQUIRED_KINDS: frozenset[UploadKind] = frozenset({UploadKind.BILLING})


class ResourceType(StrEnum):
    """Normalized resource categories the rules reason about."""

    DISK = "disk"
    VM = "vm"
    PUBLIC_IP = "public_ip"
    SNAPSHOT = "snapshot"
    OTHER = "other"


class Confidence(StrEnum):
    """How strongly a finding is supported: confirmed by inventory/metrics/explicit signal, or heuristic."""

    HIGH = "high"
    SUSPECTED = "suspected"


class FindingStatus(StrEnum):
    """Human review state of a finding."""

    OPEN = "open"
    APPROVED = "approved"
    IGNORED = "ignored"


class FindingAction(StrEnum):
    """Human review actions; their allowed transitions are configuration (`findings.transitions`)."""

    APPROVE = "approve"
    IGNORE = "ignore"
    REOPEN = "reopen"


class ExecutionOutcome(StrEnum):
    """Result of executing one finding's remediation commands (ADR 0004)."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
    DRY_RUN = "dry_run"


class ScriptFormat(StrEnum):
    """Formats of the exported remediation script."""

    SH = "sh"
    PY = "py"
