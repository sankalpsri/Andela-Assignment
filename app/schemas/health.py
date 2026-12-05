"""Health-check response contract."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    """Liveness payload returned by GET /api/v1/health."""

    model_config = ConfigDict(frozen=True)

    status: Literal["ok"]
    app: str
    version: str
    environment: str
