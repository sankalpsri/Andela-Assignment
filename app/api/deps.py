"""FastAPI dependencies shared by routers."""

from fastapi import Request

from app.config.settings import Settings


def get_app_settings(request: Request) -> Settings:
    """Return the settings the running app was built with (set in `create_app`)."""
    settings: Settings = request.app.state.settings
    return settings
