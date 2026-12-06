"""Upload endpoints: ingest billing / inventory / metrics files."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile, status

from app.api.deps import get_app_settings, get_container
from app.api.pagination import PageParams, page_params
from app.bootstrap import Container
from app.config.settings import Settings
from app.core.enums import Provider, UploadKind
from app.core.ingestion.models import UploadRequest
from app.core.ingestion.service import UploadService
from app.schemas.base import PageRead
from app.schemas.upload import UploadRead, UploadReportRead

router = APIRouter(prefix="/uploads", tags=["uploads"])


def get_upload_service(container: Annotated[Container, Depends(get_container)]) -> UploadService:
    """The upload use-case service."""
    return container.services.uploads


ServiceDep = Annotated[UploadService, Depends(get_upload_service)]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=UploadReportRead,
    summary="Upload a billing, inventory or metrics file (CSV or JSON)",
    responses={409: {"description": "Same file already uploaded"}, 413: {"description": "File too large"}},
)
def create_upload(
    service: ServiceDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    file: Annotated[UploadFile, File(description="CSV or JSON export")],
    kind: Annotated[UploadKind | None, Form(description="Optional; detected from the file's columns")] = None,
    provider: Annotated[Provider | None, Form(description="Optional; auto-detected from the file")] = None,
) -> UploadReportRead:
    """Detect the format, normalize and store the rows; report accepted / skipped / rejected rows."""
    content = file.file.read(settings.ingestion.max_upload_bytes + 1)  # one extra byte detects oversize
    report = service.ingest(UploadRequest(file.filename or "", content, kind, provider))
    return UploadReportRead.model_validate(report)


@router.get("", response_model=PageRead[UploadRead], summary="List uploads (newest first)")
def list_uploads(service: ServiceDep, page: Annotated[PageParams, Depends(page_params)]) -> PageRead[UploadRead]:
    """Paginated uploads."""
    result = service.list_page(page.limit, page.offset)
    return PageRead[UploadRead].model_validate(result)


@router.get("/{upload_id}", response_model=UploadRead, summary="Get one upload")
def get_upload(service: ServiceDep, upload_id: int) -> UploadRead:
    """One upload by id (404 if unknown)."""
    return UploadRead.model_validate(service.get(upload_id))
