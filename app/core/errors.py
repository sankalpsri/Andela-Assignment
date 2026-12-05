"""Application exception hierarchy (AGENTS.md §6). Infrastructure errors are translated into these."""


class CCOError(Exception):
    """Base class for all application errors."""


class ConfigurationError(CCOError):
    """Invalid or missing configuration."""


class ValidationError(CCOError):
    """Input failed validation."""


class PayloadTooLargeError(ValidationError):
    """An uploaded payload exceeds the configured size limit."""


class NotFoundError(CCOError):
    """A requested entity does not exist."""


class ConflictError(CCOError):
    """The request conflicts with current state (duplicate, invalid transition)."""


class PersistenceError(CCOError):
    """A database operation failed."""


class AuthenticationError(CCOError):
    """Missing or invalid credentials."""


class RemediationError(CCOError):
    """A remediation plan cannot be generated safely (unsupported kind, invalid resource ID, missing value)."""
