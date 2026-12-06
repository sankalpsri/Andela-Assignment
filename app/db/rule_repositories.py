"""SQLAlchemy implementation of the rule-override port."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.rules.overrides import RuleOverride
from app.db.models import RuleOverrideRow


class SqlRuleOverrideStore:
    """`RuleOverrideStore` over one session (one transaction)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def all(self) -> list[RuleOverride]:
        """Every saved override, by rule id."""
        rows = self._session.scalars(select(RuleOverrideRow).order_by(RuleOverrideRow.rule_id))
        return [
            RuleOverride(row.rule_id, row.is_enabled, dict(row.params), row.updated_by, row.updated_at) for row in rows
        ]

    def save(self, override: RuleOverride) -> None:
        """Insert or replace the override of one rule."""
        self._session.merge(
            RuleOverrideRow(
                rule_id=override.rule_id,
                is_enabled=override.is_enabled,
                params=dict(override.params),
                updated_by=override.updated_by,
                updated_at=override.updated_at,
            )
        )

    def delete(self, rule_id: str) -> None:
        """Remove one rule's override (no-op when there is none)."""
        self._session.execute(delete(RuleOverrideRow).where(RuleOverrideRow.rule_id == rule_id))
