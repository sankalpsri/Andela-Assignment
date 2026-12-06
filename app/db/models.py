"""ORM models for the six tables in ARCHITECTURE.md "## 4. Data model" (+ approved additions)."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import Confidence, FindingStatus, Provider, UploadKind
from app.core.field_limits import (
    CURRENCY_LEN,
    LONG_LEN,
    MEDIUM_LEN,
    RESOURCE_ID_LEN,
    SHA256_HEX_LEN,
    SHORT_LEN,
)
from app.core.time import utc_now
from app.db.base import Base
from app.db.types import UTCDateTime, decimal_type, enum_type, json_type


class Upload(Base):
    """One uploaded billing / inventory / metrics file."""

    __tablename__ = "uploads"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[Provider | None] = mapped_column(enum_type(Provider))  # None = mixed-provider file
    kind: Mapped[UploadKind] = mapped_column(enum_type(UploadKind))
    filename: Mapped[str] = mapped_column(String(LONG_LEN))
    row_count: Mapped[int] = mapped_column(default=0)
    rejected_rows: Mapped[int] = mapped_column(default=0)
    file_sha256: Mapped[str] = mapped_column(String(SHA256_HEX_LEN), unique=True)
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)

    line_items: Mapped[list["LineItem"]] = relationship(back_populates="upload", passive_deletes=True)


class LineItem(Base):
    """A normalized (FOCUS-inspired) billing line item."""

    __tablename__ = "line_items"
    __table_args__ = (
        # R6: overlapping exports upsert on this natural key (latest upload wins).
        UniqueConstraint(
            "provider", "resource_id", "usage_type", "charge_period_start", name="uq_line_items_natural_key"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    upload_id: Mapped[int] = mapped_column(ForeignKey("uploads.id", ondelete="CASCADE"), index=True)
    provider: Mapped[Provider] = mapped_column(enum_type(Provider))
    resource_id: Mapped[str] = mapped_column(String(RESOURCE_ID_LEN), index=True)
    resource_type: Mapped[str] = mapped_column(String(SHORT_LEN))
    service_name: Mapped[str] = mapped_column(String(MEDIUM_LEN))
    region: Mapped[str | None] = mapped_column(String(SHORT_LEN))
    usage_type: Mapped[str] = mapped_column(String(LONG_LEN))
    charge_period_start: Mapped[datetime] = mapped_column(UTCDateTime())
    billed_cost: Mapped[Decimal] = mapped_column(decimal_type())
    currency: Mapped[str] = mapped_column(String(CURRENCY_LEN))
    usage_quantity: Mapped[Decimal | None] = mapped_column(decimal_type())
    usage_unit: Mapped[str | None] = mapped_column(String(SHORT_LEN))
    account_id: Mapped[str | None] = mapped_column(String(MEDIUM_LEN))
    tags: Mapped[dict[str, Any]] = mapped_column(json_type(), default=dict)

    upload: Mapped[Upload] = relationship(back_populates="line_items")


class InventoryItem(Base):
    """Optional resource inventory snapshot. Keyed by (provider, resource_id): latest upload wins."""

    __tablename__ = "inventory"

    provider: Mapped[Provider] = mapped_column(enum_type(Provider), primary_key=True)
    resource_id: Mapped[str] = mapped_column(String(RESOURCE_ID_LEN), primary_key=True)
    resource_type: Mapped[str] = mapped_column(String(SHORT_LEN))
    state: Mapped[str] = mapped_column(String(SHORT_LEN))
    attached_to: Mapped[str | None] = mapped_column(String(RESOURCE_ID_LEN))
    created_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    upload_id: Mapped[int | None] = mapped_column(ForeignKey("uploads.id", ondelete="SET NULL"))


class Metric(Base):
    """Optional utilization metrics. Keyed by (provider, resource_id): latest upload wins."""

    __tablename__ = "metrics"
    __table_args__ = (
        CheckConstraint("avg_cpu_pct >= 0 AND avg_cpu_pct <= 100", name="avg_cpu_pct_range"),
        CheckConstraint("period_days > 0", name="period_days_positive"),
    )

    provider: Mapped[Provider] = mapped_column(enum_type(Provider), primary_key=True)
    resource_id: Mapped[str] = mapped_column(String(RESOURCE_ID_LEN), primary_key=True)
    avg_cpu_pct: Mapped[float]
    period_days: Mapped[int]
    upload_id: Mapped[int | None] = mapped_column(ForeignKey("uploads.id", ondelete="SET NULL"))


class Finding(Base):
    """A detected waste item produced by a rule."""

    __tablename__ = "findings"
    __table_args__ = (UniqueConstraint("rule_id", "provider", "resource_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[str] = mapped_column(String(SHORT_LEN), index=True)
    provider: Mapped[Provider] = mapped_column(enum_type(Provider))
    resource_id: Mapped[str] = mapped_column(String(RESOURCE_ID_LEN))
    resource_type: Mapped[str] = mapped_column(String(SHORT_LEN))
    region: Mapped[str | None] = mapped_column(String(SHORT_LEN))
    currency: Mapped[str | None] = mapped_column(String(CURRENCY_LEN))  # R10: savings are summed per currency
    est_monthly_savings: Mapped[Decimal] = mapped_column(decimal_type())
    confidence: Mapped[Confidence] = mapped_column(enum_type(Confidence))
    evidence: Mapped[list[str]] = mapped_column(json_type(), default=list)
    status: Mapped[FindingStatus] = mapped_column(enum_type(FindingStatus), default=FindingStatus.OPEN, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, onupdate=utc_now)

    audit_events: Mapped[list["AuditEvent"]] = relationship(
        back_populates="finding", passive_deletes=True, order_by="AuditEvent.at"
    )


class AuditEvent(Base):
    """Immutable record of a human action on a finding (R12: includes the actor)."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(SHORT_LEN))
    from_status: Mapped[FindingStatus] = mapped_column(enum_type(FindingStatus))  # before (AGENTS §9)
    to_status: Mapped[FindingStatus] = mapped_column(enum_type(FindingStatus))  # after
    note: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(MEDIUM_LEN))
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)

    finding: Mapped[Finding] = relationship(back_populates="audit_events")


class RuleOverrideRow(Base):
    """A rule customization saved from the dashboard (applied on top of `rules.*`)."""

    __tablename__ = "rule_overrides"
    rule_id: Mapped[str] = mapped_column(String(SHORT_LEN), primary_key=True)
    is_enabled: Mapped[bool]
    params: Mapped[dict[str, float]] = mapped_column(json_type(), default=dict)
    updated_by: Mapped[str] = mapped_column(String(MEDIUM_LEN))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
