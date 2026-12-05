"""structlog for the dashboard process: UTC ISO timestamps, level, logger name; console or JSON."""

import logging
import sys
from collections.abc import Callable

import structlog
from structlog.types import Processor

from dashboard.config import DashboardLoggingSettings

ROOT_LOGGER = "dashboard"  # parent of every dashboard module logger

_RENDERERS: dict[str, Callable[[], Processor]] = {
    "json": structlog.processors.JSONRenderer,
    "console": structlog.dev.ConsoleRenderer,
}


def configure_logging(settings: DashboardLoggingSettings) -> None:
    """Configure structlog once for the dashboard process (idempotent).

    Events go to stderr through the `dashboard` stdlib logger, which does not propagate, so
    Streamlit's own logging setup is left untouched.
    """
    level = logging.getLevelNamesMapping()[settings.level]
    root = logging.getLogger(ROOT_LOGGER)
    root.setLevel(level)
    root.propagate = False
    if not root.handlers:
        root.addHandler(logging.StreamHandler(sys.stderr))
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.stdlib.add_logger_name,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            _RENDERERS[settings.format](),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )
