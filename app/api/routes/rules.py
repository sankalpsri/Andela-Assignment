"""Rule customization endpoints: list the rules, save a rule's settings, reset it to the defaults."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path

from app.api.actor import request_actor
from app.api.deps import get_container
from app.bootstrap import Container
from app.core.field_limits import SHORT_LEN
from app.core.rules.settings_service import RuleSettingsService
from app.schemas.rules import RuleSettingsList, RuleSettingsRead, RuleSettingsUpdate

router = APIRouter(prefix="/rules", tags=["rules"])


def get_rule_settings_service(container: Annotated[Container, Depends(get_container)]) -> RuleSettingsService:
    """The rule customization service."""
    return container.services.rules


ServiceDep = Annotated[RuleSettingsService, Depends(get_rule_settings_service)]
RuleId = Annotated[str, Path(pattern=r"^[a-z][a-z0-9_]*$", max_length=SHORT_LEN)]
NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Unknown rule"}}  # reason: OpenAPI


@router.get("", response_model=RuleSettingsList, summary="Every rule with its effective settings")
def list_rules(service: ServiceDep) -> RuleSettingsList:
    """Enabled flag, parameters with their defaults and bounds, and who changed them last."""
    return RuleSettingsList(items=[RuleSettingsRead.model_validate(item) for item in service.list()])


@router.put(
    "/{rule_id}",
    response_model=RuleSettingsRead,
    summary="Save a rule's settings (applied from the next analysis run)",
    responses={**NOT_FOUND, 422: {"description": "Unknown parameter or value out of range"}},
)
def save_rule(
    service: ServiceDep, rule_id: RuleId, actor: Annotated[str, Depends(request_actor)], request: RuleSettingsUpdate
) -> RuleSettingsRead:
    """Parameters left out keep their current value."""
    return RuleSettingsRead.model_validate(service.update(rule_id, request.is_enabled, request.params, actor))


@router.delete(
    "/{rule_id}",
    response_model=RuleSettingsRead,
    summary="Reset a rule to the configured defaults",
    responses=NOT_FOUND,
)
def reset_rule(service: ServiceDep, rule_id: RuleId) -> RuleSettingsRead:
    """Removes the saved customization."""
    return RuleSettingsRead.model_validate(service.reset(rule_id))
