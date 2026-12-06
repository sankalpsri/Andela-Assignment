"""Findings review use cases: list, get, and apply an action (approve / ignore / reopen) with audit."""

from collections.abc import Mapping

import structlog

from app.core.enums import FindingAction, FindingStatus
from app.core.errors import ConflictError, NotFoundError
from app.core.findings.config import Transition
from app.core.findings.models import FindingDetail, FindingFilter, FindingView, NewAuditEvent
from app.core.interfaces import Clock, FindingStore, UnitOfWork, WorkflowRepositories
from app.core.paging import Page

logger = structlog.stdlib.get_logger(__name__)


def _require(detail: FindingDetail | None, finding_id: int) -> FindingDetail:
    if detail is None:
        raise NotFoundError(f"finding {finding_id} not found")
    return detail


class FindingService:
    """Reads findings and changes their status through the configured transition map."""

    def __init__(
        self,
        unit_of_work: UnitOfWork[WorkflowRepositories],
        transitions: Mapping[FindingAction, Transition],
        clock: Clock,
    ) -> None:
        self._uow = unit_of_work
        self._transitions = transitions
        self._clock = clock

    def list_page(self, filters: FindingFilter, limit: int, offset: int) -> Page[FindingView]:
        """Filtered findings, largest savings first.

        Raises:
            PersistenceError: if the query fails.
        """
        with self._uow() as repositories:
            return repositories.findings.list_page(filters, limit, offset)

    def get(self, finding_id: int) -> FindingDetail:
        """One finding with its audit trail.

        Raises:
            NotFoundError: if the finding does not exist.
            PersistenceError: if the query fails.
        """
        with self._uow() as repositories:
            return _require(repositories.findings.get(finding_id), finding_id)

    def allowed_actions(self, status: FindingStatus) -> list[FindingAction]:
        """Actions the transition map allows from `status`, in configuration order (no I/O)."""
        return [action for action, transition in self._transitions.items() if status in transition.from_statuses]

    def apply(self, finding_id: int, action: FindingAction, actor: str, note: str | None) -> FindingDetail:
        """Change the finding's status and append an audit entry, atomically.

        Raises:
            NotFoundError: if the finding does not exist.
            ConflictError: if the action is not allowed from the current status (also when another
                request changed it first).
            PersistenceError: if storing fails (nothing is changed).
        """
        transition = self._transitions[action]
        with self._uow() as repositories:
            store = repositories.findings
            current = _require(store.get(finding_id), finding_id).finding.status
            self._change(store, finding_id, action, transition, current)
            now = self._clock.now()
            store.add_audit_event(NewAuditEvent(finding_id, action, current, transition.to_status, actor, note, now))
            updated = _require(store.get(finding_id), finding_id)
        logger.info(
            "finding_status_changed",
            finding_id=finding_id,
            action=action.value,
            from_status=current.value,
            to_status=transition.to_status.value,
        )  # the actor is not logged: it may be a name or an email (PII)
        return updated

    def _change(
        self,
        store: FindingStore,
        finding_id: int,
        action: FindingAction,
        transition: Transition,
        current: FindingStatus,
    ) -> None:
        conflict = ConflictError(f"cannot {action.value} finding {finding_id}: its status is '{current}'")
        if current not in transition.from_statuses:
            raise conflict
        if not store.set_status(finding_id, transition.from_statuses, transition.to_status, self._clock.now()):
            raise conflict  # changed by a concurrent request between read and write
