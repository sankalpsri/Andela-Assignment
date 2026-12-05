"""Structured logging (structlog) for the whole process, including stdlib loggers (uvicorn, SQLAlchemy).

Every event carries an ISO-8601 UTC timestamp, level, logger name and any context bound through
`structlog.contextvars` (e.g. `correlation_id`). Values under sensitive keys are masked.
"""

import logging
import sys
from collections.abc import Callable, Mapping
from typing import Any

import structlog
from structlog.types import EventDict, Processor, WrappedLogger

from app.config.settings import LoggingSettings

_RENDERERS: dict[str, Callable[[], Processor]] = {
    "json": structlog.processors.JSONRenderer,
    "console": structlog.dev.ConsoleRenderer,
}


class RedactSensitiveValues:
    """structlog processor: masks values whose key contains any configured sensitive fragment (recursive)."""

    def __init__(self, sensitive_fragments: tuple[str, ...], mask: str) -> None:
        self._fragments = tuple(fragment.lower() for fragment in sensitive_fragments)
        self._mask = mask

    def __call__(self, _logger: WrappedLogger, _method: str, event_dict: EventDict) -> EventDict:
        """Return the event with values under sensitive keys masked."""
        return {key: self._redact(key, value) for key, value in event_dict.items()}

    def _is_sensitive(self, key: str) -> bool:
        lowered = key.lower()
        return any(fragment in lowered for fragment in self._fragments)

    def _redact(self, key: str, value: Any) -> Any:
        if self._is_sensitive(key):
            return self._mask
        if isinstance(value, Mapping):
            return {inner_key: self._redact(str(inner_key), inner) for inner_key, inner in value.items()}
        return value


def configure_logging(settings: LoggingSettings) -> None:
    """Configure structlog and route stdlib logging through the same processors and renderer."""
    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        RedactSensitiveValues(settings.redact_keys, settings.redaction_mask),
    ]
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.format_exc_info,
            _RENDERERS[settings.format](),
        ],
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(settings.level)


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a structured logger: `log.info("event_name", key=value)`."""
    logger: structlog.stdlib.BoundLogger = structlog.stdlib.get_logger(name)
    return logger
