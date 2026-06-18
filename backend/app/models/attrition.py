"""Attrition-risk models (HR programme Phase 2 — AI-assisted, HITL-gated).

A heuristic flight-risk scan over active staff (the prediction) whose signals
are drawn from the talent-lifecycle modules — recent appraisal ratings, active
loans, lapsed mandatory training, tenure — paired with an **AI-drafted
retention action** that is never auto-applied: it is staged in
``recommended_action`` (status ``pending``) until a manager accepts it by
acknowledging the risk (root ``CLAUDE.md`` rule #2).

Portable SQLAlchemy 2 types only; every mutation is audited by the service.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, Text, Uuid
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.employee import Employee


class RiskBand(str, enum.Enum):
    low = "low"
    medium = "medium"
    high = "high"


class RiskStatus(str, enum.Enum):
    open = "open"                # flagged, awaiting review
    acknowledged = "acknowledged"  # accepted — retention action owned by HR
    dismissed = "dismissed"      # not a concern / false positive


class RetentionActionStatus(str, enum.Enum):
    """State of the AI-drafted retention action (the HITL gate)."""

    none = "none"
    pending = "pending"      # AI draft awaiting a human decision
    accepted = "accepted"    # manager acknowledged → action adopted
    rejected = "rejected"    # discarded


class AttritionRisk(Base, TimestampMixin):
    """One employee's current attrition-risk assessment."""

    __tablename__ = "attrition_risks"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=False, index=True
    )
    employee_name: Mapped[str] = mapped_column(String(160), nullable=False)
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)  # 0–100
    band: Mapped[RiskBand] = mapped_column(
        SAEnum(RiskBand, name="riskband", native_enum=False),
        default=RiskBand.low,
        nullable=False,
    )
    # Human-readable signals that drove the score.
    factors: Mapped[list[Any]] = mapped_column(JSON, server_default="[]", nullable=False)

    # AI-drafted retention action (HITL gate — never auto-applied).
    recommended_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_action_status: Mapped[RetentionActionStatus] = mapped_column(
        SAEnum(RetentionActionStatus, name="retentionactionstatus", native_enum=False),
        default=RetentionActionStatus.none,
        nullable=False,
    )

    status: Mapped[RiskStatus] = mapped_column(
        SAEnum(RiskStatus, name="riskstatus", native_enum=False),
        default=RiskStatus.open,
        nullable=False,
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_scan_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    employee: Mapped[Employee] = relationship("Employee", lazy="noload")
