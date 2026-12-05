"""Turns planted resources into the expected-findings document."""

from collections.abc import Iterable
from typing import Any

from sample_generator.config import Expectation, SampleConfig
from sample_generator.model import PlantedResource


def expectation_for(planted: PlantedResource, expectations: dict[str, Expectation]) -> Expectation | None:
    """The finding a planted resource must produce, or None for decoys/noise."""
    return expectations.get(f"{planted.provider}.{planted.role}")


def build_expected_findings(cfg: SampleConfig, planted: Iterable[PlantedResource]) -> dict[str, Any]:
    """Document listing every planted finding and every decoy that must not be flagged."""
    findings: list[dict[str, str]] = []
    decoys: list[dict[str, str]] = []
    for resource in planted:
        expected = expectation_for(resource, cfg.expectations)
        target = findings if expected else decoys
        target.append(_finding(resource, expected) if expected else _decoy(resource))
    return {
        "seed": cfg.seed,
        "period": {"start": _start(cfg), "end": cfg.period.end_date.isoformat(), "days": cfg.period.days},
        "findings": findings,
        "decoys": decoys,
    }


def _finding(resource: PlantedResource, expected: Expectation) -> dict[str, str]:
    return {
        "provider": resource.provider,
        "rule_id": expected.rule_id,
        "resource_id": resource.resource_id,
        "confidence": expected.confidence,
    }


def _decoy(resource: PlantedResource) -> dict[str, str]:
    return {"provider": resource.provider, "role": resource.role, "resource_id": resource.resource_id}


def _start(cfg: SampleConfig) -> str:
    from datetime import timedelta

    return (cfg.period.end_date - timedelta(days=cfg.period.days - 1)).isoformat()
