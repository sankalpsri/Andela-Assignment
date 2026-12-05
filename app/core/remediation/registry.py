"""Generator lookup by (provider, resource type): a dict, never if/else on kinds."""

from collections.abc import Iterable

from app.core.enums import Provider, ResourceType
from app.core.errors import ConfigurationError, RemediationError
from app.core.findings.models import FindingView
from app.core.remediation.base import RemediationGenerator


class GeneratorRegistry:
    """Holds one generator per (provider, resource type)."""

    def __init__(self, generators: Iterable[RemediationGenerator]) -> None:
        self._generators: dict[tuple[str, str], RemediationGenerator] = {}
        for generator in generators:
            key = _key(*generator.key)
            if key in self._generators:
                raise ConfigurationError(f"two remediation generators for {key}")
            self._generators[key] = generator

    @property
    def keys(self) -> frozenset[tuple[str, str]]:
        """Supported (provider, resource type) pairs."""
        return frozenset(self._generators)

    def for_finding(self, finding: FindingView) -> RemediationGenerator:
        """The generator for the finding's provider and resource type.

        Raises:
            RemediationError: if no generator supports that kind of resource.
        """
        generator = self._generators.get(_key(finding.provider, finding.resource_type))
        if generator is None:
            raise RemediationError(f"no remediation for {finding.provider}/{finding.resource_type} resources")
        return generator


def _key(provider: Provider | str, resource_type: ResourceType | str) -> tuple[str, str]:
    """Plain-string key: stored findings carry the resource type as text."""
    return str(provider), str(resource_type)
