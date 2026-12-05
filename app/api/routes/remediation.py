"""Remediation endpoints: a finding's plan and the script for approved findings (generate-only, ADR 0002)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response

from app.api.deps import get_container
from app.bootstrap import Container
from app.core.enums import ScriptFormat
from app.core.remediation.service import RemediationService
from app.schemas.remediation import RemediationPlanRead

router = APIRouter(tags=["remediation"])


def get_remediation_service(container: Annotated[Container, Depends(get_container)]) -> RemediationService:
    """The remediation use-case service."""
    return container.services.remediation


ServiceDep = Annotated[RemediationService, Depends(get_remediation_service)]


@router.get(
    "/findings/{finding_id}/remediation",
    response_model=RemediationPlanRead,
    summary="Generated decommission steps for one finding (CLI and Python SDK)",
    responses={404: {"description": "Unknown finding"}, 422: {"description": "Unsupported or invalid resource"}},
)
def get_plan(service: ServiceDep, finding_id: Annotated[int, Path(gt=0)]) -> RemediationPlanRead:
    """Preview the steps; nothing is executed."""
    return RemediationPlanRead.model_validate(service.plan(finding_id))


@router.get(
    "/remediation/script",
    summary="Download a dry-run-by-default script for all approved findings",
    response_class=Response,
    responses={200: {"content": {"text/x-shellscript": {}, "text/x-python": {}}}, 422: {"description": "None"}},
)
def get_script(service: ServiceDep, format: ScriptFormat = ScriptFormat.SH) -> Response:
    """Approved findings only; review the file before running it with DRY_RUN=0."""
    script = service.script(format)
    disposition = f'attachment; filename="{script.filename}"'
    return Response(script.content, media_type=script.media_type, headers={"Content-Disposition": disposition})
