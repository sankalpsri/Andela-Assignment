"""Summary endpoint: spend and savings KPIs for the dashboard."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_container
from app.bootstrap import Container
from app.core.findings.summary import SummaryService
from app.schemas.summary import SummaryRead

router = APIRouter(prefix="/summary", tags=["summary"])


def get_summary_service(container: Annotated[Container, Depends(get_container)]) -> SummaryService:
    """The summary use-case service."""
    return container.services.summary


@router.get("", response_model=SummaryRead, summary="Spend and savings per currency, with breakdowns")
def get_summary(service: Annotated[SummaryService, Depends(get_summary_service)]) -> SummaryRead:
    """KPIs: total spend, potential and approved monthly savings, by rule, provider and region."""
    return SummaryRead.model_validate(service.summary())
