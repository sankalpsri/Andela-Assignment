"""Workflow and summary configuration (validated at startup as part of `Settings`)."""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.enums import FindingAction, FindingStatus


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Transition(_Frozen):
    """Where an action may start from and where it leads."""

    from_statuses: frozenset[FindingStatus] = Field(min_length=1)
    to_status: FindingStatus


class FindingsConfig(_Frozen):
    """`findings.*`: the status transition map."""

    transitions: dict[FindingAction, Transition]

    @model_validator(mode="after")
    def _every_action_configured(self) -> Self:
        missing = set(FindingAction) - self.transitions.keys()
        if missing:
            raise ValueError(f"findings.transitions has no entry for: {', '.join(sorted(missing))}")
        return self


class SummaryConfig(_Frozen):
    """`summary.*`: which statuses count toward potential and approved savings."""

    potential_statuses: frozenset[FindingStatus] = Field(min_length=1)
    approved_statuses: frozenset[FindingStatus] = Field(min_length=1)
