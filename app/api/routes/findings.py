"""Findings endpoints: list, detail and the review actions (approve / ignore / reopen)."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query

from app.api.actor import request_actor
from app.api.deps import get_container
from app.api.pagination import PageParams, page_params
from app.bootstrap import Container
from app.core.enums import Confidence, FindingAction, FindingStatus, Provider
from app.core.field_limits import SHORT_LEN
from app.core.findings.models import FindingDetail, FindingFilter
from app.core.findings.service import FindingService
from app.schemas.base import PageRead
from app.schemas.finding import FindingActionRequest, FindingDetailRead, FindingRead

router = APIRouter(prefix="/findings", tags=["findings"])


def get_finding_service(container: Annotated[Container, Depends(get_container)]) -> FindingService:
    """The findings use-case service."""
    return container.services.findings


ServiceDep = Annotated[FindingService, Depends(get_finding_service)]
FindingId = Annotated[int, Path(gt=0)]


def _with_actions(finding: FindingRead, service: FindingService) -> FindingRead:
    """Add the actions allowed from the finding's status, so clients offer only those."""
    return finding.model_copy(update={"allowed_actions": service.allowed_actions(finding.status)})


def _detail(detail: FindingDetail, service: FindingService) -> FindingDetailRead:
    read = FindingDetailRead.model_validate(detail)
    return read.model_copy(update={"finding": _with_actions(read.finding, service)})


def finding_filter(
    provider: Provider | None = None,
    rule_id: Annotated[str | None, Query(min_length=1, max_length=SHORT_LEN)] = None,
    status: FindingStatus | None = None,
    confidence: Confidence | None = None,
    min_savings: Annotated[Decimal | None, Query(ge=0)] = None,
) -> FindingFilter:
    """Validated list filters."""
    return FindingFilter(provider, rule_id, status, confidence, min_savings)


@router.get("", response_model=PageRead[FindingRead], summary="List findings (largest savings first)")
def list_findings(
    service: ServiceDep,
    filters: Annotated[FindingFilter, Depends(finding_filter)],
    page: Annotated[PageParams, Depends(page_params)],
) -> PageRead[FindingRead]:
    """Filtered, paginated findings."""
    page_read = PageRead[FindingRead].model_validate(service.list_page(filters, page.limit, page.offset))
    return page_read.model_copy(update={"items": [_with_actions(item, service) for item in page_read.items]})


@router.get("/{finding_id}", response_model=FindingDetailRead, summary="Get a finding with its audit trail")
def get_finding(service: ServiceDep, finding_id: FindingId) -> FindingDetailRead:
    """One finding (404 if unknown)."""
    return _detail(service.get(finding_id), service)


@router.post(
    "/{finding_id}/{action}",
    response_model=FindingDetailRead,
    summary="Approve, ignore or reopen a finding",
    responses={404: {"description": "Unknown finding"}, 409: {"description": "Not allowed from current status"}},
)
def apply_action(
    service: ServiceDep,
    finding_id: FindingId,
    action: FindingAction,
    actor: Annotated[str, Depends(request_actor)],
    request: Annotated[FindingActionRequest | None, Body()] = None,
) -> FindingDetailRead:
    """Change the status through the configured transition map and record an audit entry."""
    note = request.note if request else None
    return _detail(service.apply(finding_id, action, actor, note), service)
