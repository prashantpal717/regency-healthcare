"""Performance / PMS models (HR programme Phase 2 — appraisals).

A focused appraisal slice that also feeds the NABH HRM "appraisal evidence"
objective element (A3 evidence pack):

* :class:`AppraisalCycle` — a review period (e.g. "FY2025-26 Annual").
* :class:`Appraisal` — one employee's appraisal within a cycle, moving
  ``self_review → manager_review → completed`` with human approvals at each
  step. Carries an optional **AI-drafted manager summary** that is never
  auto-saved: it lands in ``ai_summary_draft`` (status ``pending``) until a
  manager accepts it (root ``CLAUDE.md`` rule #2).
* :class:`AppraisalGoal` — a KRA/goal scored by the employee then the manager.

Ratings use a simple 1–5 scale (``Float`` so weighted averages are exact).
Portable SQLAlchemy 2 types only; every mutation is audited by the service.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
    Uuid,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.employee import Employee


class AppraisalCycleStatus(str, enum.Enum):
    """Lifecycle of an appraisal cycle."""

    draft = "draft"      # being set up
    active = "active"    # appraisals in progress
    closed = "closed"    # cycle complete


class AppraisalStatus(str, enum.Enum):
    """Where one employee's appraisal sits in the review flow."""

    self_review = "self_review"        # awaiting the employee's self-assessment
    manager_review = "manager_review"  # self done; awaiting the manager
    completed = "completed"            # finalised with an overall rating


class SummaryStatus(str, enum.Enum):
    """State of the AI-drafted manager summary (the HITL gate)."""

    none = "none"
    pending = "pending"      # AI draft awaiting manager review
    accepted = "accepted"    # manager applied the draft
    rejected = "rejected"    # manager discarded it


class AppraisalCycle(Base, TimestampMixin):
    """A named review period that appraisals belong to."""

    __tablename__ = "appraisal_cycles"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    period_label: Mapped[str | None] = mapped_column(String(40), nullable=True)  # e.g. "FY2025-26"
    status: Mapped[AppraisalCycleStatus] = mapped_column(
        SAEnum(AppraisalCycleStatus, name="appraisalcyclestatus", native_enum=False),
        default=AppraisalCycleStatus.draft,
        nullable=False,
    )
    starts_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Appraisal(Base, TimestampMixin):
    """One employee's appraisal within a cycle."""

    __tablename__ = "appraisals"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("appraisal_cycles.id"),
        nullable=False,
        index=True,
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=False, index=True
    )
    employee_name: Mapped[str] = mapped_column(String(160), nullable=False)
    manager_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=True
    )
    status: Mapped[AppraisalStatus] = mapped_column(
        SAEnum(AppraisalStatus, name="appraisalstatus", native_enum=False),
        default=AppraisalStatus.self_review,
        nullable=False,
    )

    # Self review (employee)
    self_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    self_comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    self_submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Manager review
    manager_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    manager_comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    overall_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # AI-drafted manager summary (HITL gate — never auto-applied)
    ai_summary_draft: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_summary_status: Mapped[SummaryStatus] = mapped_column(
        SAEnum(SummaryStatus, name="summarystatus", native_enum=False),
        default=SummaryStatus.none,
        nullable=False,
    )

    goals: Mapped[list[AppraisalGoal]] = relationship(
        "AppraisalGoal", back_populates="appraisal", lazy="noload"
    )
    employee: Mapped[Employee] = relationship(
        "Employee", foreign_keys=[employee_id], lazy="noload"
    )


class AppraisalGoal(Base, TimestampMixin):
    """A KRA/goal within an appraisal, scored by employee then manager."""

    __tablename__ = "appraisal_goals"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    appraisal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("appraisals.id"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    self_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    manager_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)

    appraisal: Mapped[Appraisal] = relationship("Appraisal", back_populates="goals", lazy="noload")
