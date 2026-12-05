"""Workflow configuration and startup validation of the API key."""

import pydantic
import pytest
from pydantic import SecretStr

from app.config.settings import Settings
from app.core.enums import FindingAction, FindingStatus
from app.core.findings.config import FindingsConfig


def test_default_transitions() -> None:
    transitions = Settings(_env_file=None).findings.transitions
    assert transitions[FindingAction.APPROVE].from_statuses == {FindingStatus.OPEN}
    assert transitions[FindingAction.APPROVE].to_status is FindingStatus.APPROVED
    assert transitions[FindingAction.REOPEN].from_statuses == {FindingStatus.APPROVED, FindingStatus.IGNORED}


def test_every_action_needs_a_transition() -> None:
    with pytest.raises(pydantic.ValidationError, match="reopen"):
        FindingsConfig.model_validate(
            {
                "transitions": {
                    "approve": {"from_statuses": ["open"], "to_status": "approved"},
                    "ignore": {"from_statuses": ["open"], "to_status": "ignored"},
                }
            }
        )


def test_api_key_is_required_outside_anonymous_environments() -> None:
    with pytest.raises(pydantic.ValidationError, match=r"security.api_key must be set"):
        Settings(_env_file=None, environment="prod")
    base = Settings(_env_file=None)
    secured = base.security.model_copy(update={"api_key": SecretStr("s3cr3t-value")})
    assert Settings(_env_file=None, environment="prod", security=secured).environment == "prod"
    assert "s3cr3t-value" not in repr(secured)
