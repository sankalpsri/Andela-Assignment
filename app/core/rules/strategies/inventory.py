"""Strategies based on uploaded inventory (high confidence)."""

from collections.abc import Iterable

from app.core.enums import Confidence
from app.core.rules.base import Verdict
from app.core.rules.profile import AnalysisContext, ResourceProfile


class InventoryAttachmentStrategy:
    """Waste when inventory shows no attachment or an unattached state; clear when attached."""

    def __init__(self, unattached_states: Iterable[str]) -> None:
        self._states = frozenset(state.lower() for state in unattached_states)

    def assess(self, profile: ResourceProfile, context: AnalysisContext) -> Verdict | None:
        """Judge from the inventory record; no opinion without one."""
        inventory = profile.inventory
        if inventory is None:
            return None
        if not inventory.attached_to or inventory.state.lower() in self._states:
            return Verdict.waste(Confidence.HIGH, f"Inventory: state '{inventory.state}', not attached")
        return Verdict.clear(f"Inventory: attached to {inventory.attached_to}")


class InventoryAgeStrategy:
    """Waste when inventory's creation time is at least `max_age_days` before the reference date."""

    def __init__(self, max_age_days: int) -> None:
        self._max_age_days = max_age_days

    def assess(self, profile: ResourceProfile, context: AnalysisContext) -> Verdict | None:
        """Judge from the inventory creation time; no opinion without one."""
        created = profile.inventory.created_at if profile.inventory else None
        if created is None:
            return None
        age = (context.reference_date - created.date()).days
        evidence = f"Inventory: created {created.date().isoformat()}, {age} days old (limit {self._max_age_days})"
        return Verdict.waste(Confidence.HIGH, evidence) if age >= self._max_age_days else Verdict.clear(evidence)
