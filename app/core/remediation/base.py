"""Remediation extension points."""

from typing import Protocol

from app.core.enums import Provider, ResourceType, ScriptFormat
from app.core.findings.models import FindingView
from app.core.remediation.models import RemediationPlan, ScriptBundle


class RemediationGenerator(Protocol):
    """Builds the plan for findings of one (provider, resource type)."""

    @property
    def key(self) -> tuple[Provider, ResourceType]:
        """The (provider, resource type) this generator handles."""
        ...

    def generate(self, finding: FindingView) -> RemediationPlan:
        """Render the steps for the finding.

        Raises:
            RemediationError: if the resource ID or a required value is invalid.
        """
        ...


class ScriptRenderer(Protocol):
    """Renders a bundle of plans as one script file."""

    @property
    def format(self) -> ScriptFormat:
        """The script format."""
        ...

    @property
    def media_type(self) -> str:
        """HTTP media type of the script."""
        ...

    def render(self, bundle: ScriptBundle) -> str:
        """The script text."""
        ...
