"""Remediation endpoints: a finding's plan, the script for approved findings, and running their commands (ADR 0004)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response

from app.api.actor import request_actor
from app.api.deps import get_app_settings, get_container
from app.bootstrap import Container
from app.config.settings import Settings
from app.core.enums import ScriptFormat
from app.core.errors import ValidationError
from app.core.execution.models import ExecutionRequest
from app.core.execution.service import ExecutionService
from app.core.remediation.service import RemediationService
from app.schemas.remediation import ExecutionReportRead, ExecutionRequestCreate, RemediationPlanRead

router = APIRouter(tags=["remediation"])


def get_remediation_service(container: Annotated[Container, Depends(get_container)]) -> RemediationService:
    """The remediation use-case service."""
    return container.services.remediation


def get_execution_service(container: Annotated[Container, Depends(get_container)]) -> ExecutionService:
    """The command execution use-case service."""
    return container.services.execution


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


@router.post(
    "/remediation/execute",
    response_model=ExecutionReportRead,
    summary="Run (or dry-run) the generated commands of approved findings on the API host",
    responses={422: {"description": "Disabled, too many findings, or a live run without the confirmation phrase"}},
)
def execute(
    service: Annotated[ExecutionService, Depends(get_execution_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    actor: Annotated[str, Depends(request_actor)],
    request: ExecutionRequestCreate,
) -> ExecutionReportRead:
    """Each finding runs on its own; a failure stops that finding only. Live runs are audited."""
    if len(request.finding_ids) > settings.execution.max_findings:
        raise ValidationError(f"at most {settings.execution.max_findings} findings per request")
    report = service.execute(ExecutionRequest(request.finding_ids, actor, request.dry_run, request.confirm))
    return ExecutionReportRead.model_validate(report)
