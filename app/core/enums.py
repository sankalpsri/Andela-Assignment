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


class Confidence(StrEnum):
    """How strongly a finding is supported: confirmed by inventory/metrics/explicit signal, or heuristic."""

    HIGH = "high"
    SUSPECTED = "suspected"


class FindingStatus(StrEnum):
    """Human review state of a finding."""

    OPEN = "open"
    APPROVED = "approved"
    IGNORED = "ignored"
