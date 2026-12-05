"""Paged query results shared by all list use cases."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Page[T]:
    """One page of a list query."""

    items: tuple[T, ...]
    total: int
    limit: int
    offset: int
