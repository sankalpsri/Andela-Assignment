"""Cloud billing sync: list configured sources, run a manual sync (ADR 0003)."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends

from app.api.deps import get_container
from app.bootstrap import Container
from app.core.sync.service import SyncService
from app.schemas.sync import SyncReportRead, SyncRequest, SyncSourceRead, SyncSourcesRead

router = APIRouter(prefix="/sync", tags=["sync"])


def get_sync_service(container: Annotated[Container, Depends(get_container)]) -> SyncService:
    """The sync use-case service."""
    return container.services.sync


@router.get("/sources", response_model=SyncSourcesRead, summary="Configured billing sources")
def list_sources(service: Annotated[SyncService, Depends(get_sync_service)]) -> SyncSourcesRead:
    """Sources whose settings are present; empty when none is configured."""
    return SyncSourcesRead(sources=[SyncSourceRead.model_validate(source) for source in service.sources()])


@router.post("", response_model=SyncReportRead, summary="Fetch billing exports from the configured clouds")
def run_sync(
    service: Annotated[SyncService, Depends(get_sync_service)],
    request: Annotated[SyncRequest | None, Body()] = None,
) -> SyncReportRead:
    """Fetch and ingest billing files. Safe to repeat: files ingested before are reported as `unchanged`.

    Per-source and per-file failures are reported in the body (200); 422 when no source is configured,
    a source is unknown or the look-back is out of range.
    """
    names = request.sources if request else None
    lookback_days = request.lookback_days if request else None
    return SyncReportRead.model_validate(service.run(names, lookback_days))
