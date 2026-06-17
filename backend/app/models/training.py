"""Training / L&D models (HR programme Phase 2).

A focused learning-and-development slice that also feeds the NABH HRM
induction / in-service **training evidence** element (A3 evidence pack):

* :class:`TrainingCourse` — the catalogue entry (mandatory flag + recurrence).
* :class:`TrainingSession` — a scheduled offering of a course (date, faculty,
  venue, capacity).
* :class:`TrainingRecord` — one employee's nomination → completion for a
  course. Denormalises ``course_title`` + ``is_mandatory`` so the NABH
  evaluator (and ESS) need no join, and stores the computed ``expires_on`` for
  recurring mandatory training.

Portable SQLAlchemy 2 types only; every mutation is audited by the service.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.employee import Employee


class TrainingCategory(str, enum.Enum):
    """Broad grouping for a course (drives NABH mapping + filtering)."""

    induction = "induction"        # mandatory joiner orientation
    clinical = "clinical"          # clinical skills / protocols
    safety = "safety"              # fire, BLS, patient safety, infection control
    compliance = "compliance"      # DPDP, POSH, statutory
    soft_skills = "soft_skills"


class TrainingSessionStatus(str, enum.Enum):
    scheduled = "scheduled"
    completed = "completed"
    cancelled = "cancelled"


class TrainingRecordStatus(str, enum.Enum):
    nominated = "nominated"    # enrolled, not yet attended
    completed = "completed"    # attended + passed
    cancelled = "cancelled"


class TrainingCourse(Base, TimestampMixin):
    """A catalogue course."""

    __tablename__ = "training_courses"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[TrainingCategory] = mapped_column(
        SAEnum(TrainingCategory, name="trainingcategory", native_enum=False),
        default=TrainingCategory.clinical,
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Recurrence: completion is "current" for this many days (null = never expires).
    validity_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class TrainingSession(Base, TimestampMixin):
    """A scheduled offering of a course."""

    __tablename__ = "training_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    course_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("training_courses.id"),
        nullable=False, index=True,
    )
    scheduled_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    faculty: Mapped[str | None] = mapped_column(String(160), nullable=True)
    venue: Mapped[str | None] = mapped_column(String(160), nullable=True)
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[TrainingSessionStatus] = mapped_column(
        SAEnum(TrainingSessionStatus, name="trainingsessionstatus", native_enum=False),
        default=TrainingSessionStatus.scheduled,
        nullable=False,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )

    course: Mapped[TrainingCourse] = relationship("TrainingCourse", lazy="noload")


class TrainingRecord(Base, TimestampMixin):
    """One employee's nomination / completion for a course."""

    __tablename__ = "training_records"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=False, index=True
    )
    employee_name: Mapped[str] = mapped_column(String(160), nullable=False)
    course_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("training_courses.id"),
        nullable=False, index=True,
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("training_sessions.id"), nullable=True
    )
    # Denormalised from the course so the NABH evaluator + ESS need no join.
    course_title: Mapped[str] = mapped_column(String(200), nullable=False)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[TrainingRecordStatus] = mapped_column(
        SAEnum(TrainingRecordStatus, name="trainingrecordstatus", native_enum=False),
        default=TrainingRecordStatus.nominated,
        nullable=False,
    )
    completed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )

    employee: Mapped[Employee] = relationship("Employee", lazy="noload")
