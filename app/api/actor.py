"""Who performs a finding action (R12): read from the configured actor header."""

import re
from typing import Annotated

from fastapi import Depends, Request

from app.api.deps import get_app_settings
from app.config.settings import Settings
from app.core.errors import ValidationError


def request_actor(request: Request, settings: Annotated[Settings, Depends(get_app_settings)]) -> str:
    """The actor name from the header.

    Raises:
        ValidationError: if the header is missing or does not match `http.actor_pattern` (→ 422).
    """
    header = settings.http.actor_header
    actor = request.headers.get(header, "").strip()
    if not re.fullmatch(settings.http.actor_pattern, actor):
        raise ValidationError(f"header {header} is required and must match {settings.http.actor_pattern}")
    return actor
