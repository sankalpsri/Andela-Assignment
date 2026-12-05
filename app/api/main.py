"""FastAPI application factory and ASGI entry point (`uvicorn app.api.main:app`)."""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import FastAPI

from app.api.routes import health
from app.config.settings import Settings, get_settings
from app.db.database import Database

logger = logging.getLogger(__name__)


def _build_lifespan(settings: Settings) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    """Startup: build the database and create tables. Shutdown: dispose of the engine."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(settings)
        database.create_schema()
        app.state.database = database
        try:
            yield
        finally:
            database.dispose()

    return lifespan


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app with all routers mounted under the configured API prefix.

    Args:
        settings: Optional settings override (tests); defaults to the cached process settings.

    Returns:
        A configured FastAPI instance. OpenAPI UI is served at /docs.
    """
    resolved = settings or get_settings()
    app = FastAPI(
        title=resolved.app_name,
        version=resolved.app_version,
        lifespan=_build_lifespan(resolved),
    )
    app.state.settings = resolved
    app.include_router(health.router, prefix=resolved.api_v1_prefix)
    logger.info("app_created env=%s prefix=%s", resolved.environment, resolved.api_v1_prefix)
    return app


app = create_app()
