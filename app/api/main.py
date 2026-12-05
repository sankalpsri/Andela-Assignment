"""FastAPI application factory and ASGI entry point (`uvicorn app.api.main:app`)."""

import logging

from fastapi import FastAPI

from app.api.routes import health
from app.config.settings import Settings, get_settings

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app with all routers mounted under the configured API prefix.

    Args:
        settings: Optional settings override (tests); defaults to the cached process settings.

    Returns:
        A configured FastAPI instance. OpenAPI UI is served at /docs.
    """
    resolved = settings or get_settings()
    app = FastAPI(title=resolved.app_name, version=resolved.app_version)
    app.state.settings = resolved
    app.include_router(health.router, prefix=resolved.api_v1_prefix)
    logger.info("app_created env=%s prefix=%s", resolved.environment, resolved.api_v1_prefix)
    return app


app = create_app()
