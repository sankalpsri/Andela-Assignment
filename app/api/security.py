"""API-key authentication for the versioned routes (health stays open)."""

import hmac
from typing import Annotated

from fastapi import Depends, Request

from app.api.deps import get_app_settings
from app.config.settings import Settings
from app.core.errors import AuthenticationError


def require_api_key(request: Request, settings: Annotated[Settings, Depends(get_app_settings)]) -> None:
    """Reject the request unless it carries the configured key (no-op when no key is configured).

    Raises:
        AuthenticationError: if the key is missing or wrong (→ 401).
    """
    expected = settings.security.api_key
    if expected is None:
        return
    supplied = request.headers.get(settings.security.api_key_header, "")
    if not hmac.compare_digest(supplied.encode(), expected.get_secret_value().encode()):
        raise AuthenticationError(f"missing or invalid {settings.security.api_key_header} header")
