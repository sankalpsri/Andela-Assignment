"""Utilization metric schemas."""

from pydantic import Field

from app.core.enums import Provider
from app.core.field_limits import RESOURCE_ID_LEN
from app.schemas.base import CreateModel, ReadModel


class MetricCreate(CreateModel):
    """Utilization metric to store."""

    provider: Provider
    resource_id: str = Field(min_length=1, max_length=RESOURCE_ID_LEN)
    avg_cpu_pct: float = Field(ge=0, le=100)
    period_days: int = Field(gt=0)
    upload_id: int | None = Field(default=None, gt=0)


class MetricRead(ReadModel):
    """Utilization metric as returned by the API."""

    provider: Provider
    resource_id: str
    avg_cpu_pct: float
    period_days: int
    upload_id: int | None
