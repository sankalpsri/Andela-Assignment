"""Derives a normalized resource type from IDs / usage types using configured regex rules (G3, G5)."""

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping

from app.core.enums import Provider, ResourceType
from app.core.ingestion.schema import ResourceTypeRule


class ResourceTypeClassifier:
    """First matching rule (in configuration order) wins; unmatched resources are `other`."""

    def __init__(self, rules: Iterable[ResourceTypeRule]) -> None:
        self._rules: dict[Provider, list[tuple[str, re.Pattern[str], ResourceType]]] = defaultdict(list)
        for rule in rules:
            self._rules[rule.provider].append((rule.field, re.compile(rule.pattern, re.IGNORECASE), rule.resource_type))

    def classify(self, provider: Provider, values: Mapping[str, str | None]) -> ResourceType:
        """Resource type for a row given its normalized `resource_id`, `usage_type` and `service_name`."""
        matches = (kind for field, pattern, kind in self._rules[provider] if pattern.search(values.get(field) or ""))
        return next(matches, ResourceType.OTHER)
