"""Strategies based on what else is billed around the resource (C4, G4)."""

from collections.abc import Iterable

from app.core.enums import Confidence, ResourceType
from app.core.rules.base import Verdict
from app.core.rules.profile import AnalysisContext, ResourceProfile


class ResourceGroupPeerStrategy:
    """Suspected waste when none of the peer resource types exist in the resource's group (R3: heuristic)."""

    def __init__(self, peer_types: Iterable[ResourceType]) -> None:
        self._peer_types = frozenset(peer_types)

    def assess(self, profile: ResourceProfile, context: AnalysisContext) -> Verdict | None:
        """No opinion when the provider has no resource groups or a peer exists."""
        group = profile.resource_group
        if group is None or context.types_in_group(profile.provider, group) & self._peer_types:
            return None
        peers = ", ".join(sorted(self._peer_types))
        return Verdict.waste(
            Confidence.SUSPECTED,
            f"No {peers} billed in resource group '{group}'",
            "Billing can't show whether the address is associated, so this is a heuristic (R3)",
        )
