"""Pagination query parameters, bounded by configuration."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query

from app.api.deps import get_app_settings
from app.config.settings import Settings
from app.core.errors import ValidationError


@dataclass(frozen=True)
class PageParams:
    """Validated `limit` and `offset` query parameters (limit capped by configuration)."""

    limit: int
    offset: int


def page_params(
    settings: Annotated[Settings, Depends(get_app_settings)],
    limit: Annotated[int | None, Query(ge=1, description="Page size (default and maximum from configuration)")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageParams:
    """Resolve `limit`/`offset`.

    Raises:
        ValidationError: if `limit` exceeds the configured maximum.
    """
    resolved = settings.pagination.default_limit if limit is None else limit
    if resolved > settings.pagination.max_limit:
        raise ValidationError(f"limit must be <= {settings.pagination.max_limit}")
    return PageParams(resolved, offset)
