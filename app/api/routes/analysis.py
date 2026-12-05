"""Analysis endpoint: run the rule engine over everything ingested."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_container
from app.bootstrap import Container
from app.core.rules.service import AnalysisService
from app.schemas.analysis import AnalysisReportRead

router = APIRouter(prefix="/analysis", tags=["analysis"])


def get_analysis_service(container: Annotated[Container, Depends(get_container)]) -> AnalysisService:
    """The analysis use-case service."""
    return container.services.analysis


@router.post("/run", response_model=AnalysisReportRead, summary="Run all enabled rules and store the findings")
def run_analysis(service: Annotated[AnalysisService, Depends(get_analysis_service)]) -> AnalysisReportRead:
    """Analyze all uploaded data. Re-runnable: findings are upserted and keep their status."""
    return AnalysisReportRead.model_validate(service.run())
