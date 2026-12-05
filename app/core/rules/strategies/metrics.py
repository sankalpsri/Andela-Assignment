"""Strategies based on uploaded utilization metrics (high confidence)."""

from app.core.enums import Confidence
from app.core.rules.base import Verdict
from app.core.rules.profile import AnalysisContext, ResourceProfile


class CpuMetricStrategy:
    """Waste when average CPU is below the threshold over a long enough period; clear otherwise."""

    def __init__(self, cpu_threshold_pct: float, min_period_days: int) -> None:
        self._threshold = cpu_threshold_pct
        self._min_period_days = min_period_days

    def assess(self, profile: ResourceProfile, context: AnalysisContext) -> Verdict | None:
        """Judge from the CPU metric; no opinion without one or when its period is too short."""
        metric = profile.metric
        if metric is None or metric.period_days < self._min_period_days:
            return None
        evidence = (
            f"Average CPU {metric.avg_cpu_pct:g}% over {metric.period_days} days (threshold {self._threshold:g}%)"
        )
        idle = metric.avg_cpu_pct < self._threshold
        return Verdict.waste(Confidence.HIGH, evidence) if idle else Verdict.clear(evidence)
