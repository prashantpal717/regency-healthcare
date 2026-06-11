"""Nursing workflow models — tasks & shift handover (nurse-portal Phase 2).

Adds the two bedside-execution records that sit on top of the Phase 0/1 IPD
foundation:

- :class:`NursingTask` — a unit of bedside work (med round, dressing, vitals,
  mobilisation …) tied to an admission, with an assign → start → complete
  lifecycle.
- :class:`ShiftHandover` — a structured **SBAR** note handed from the outgoing
  to the incoming nurse for a ward/shift, with a draft → submitted →
  acknowledged lifecycle.

Conventions (``models/CLAUDE.md``):
- Portable types only (``sa.Uuid``/``String``/``Text``); enums ``native_enum=
  False`` (VARCHAR) so new values need no migration.
- Row mutations are captured by ``AuditMiddleware`` — no explicit audit calls.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class NursingTaskType(str, enum.Enum):
    medication = "medication"
    vitals = "vitals"
    hygiene = "hygiene"
    mobility = "mobility"
    wound_care = "wound_care"
    observation = "observation"
    sample_collection = "sample_collection"
    other = "other"


class TaskPriority(str, enum.Enum):
    high = "high"
    medium = "medium"
    low = "low"


class NursingTaskStatus(str, enum.Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    cancelled = "cancelled"


class HandoverShift(str, enum.Enum):
    morning = "morning"
    evening = "evening"
    night = "night"


class HandoverStatus(str, enum.Enum):
    draft = "draft"
    submitted = "submitted"
    acknowledged = "acknowledged"


class NursingTask(Base, TimestampMixin):
    """A unit of bedside nursing work tied to an admission.

    Lifecycle::

        pending → in_progress → completed
        pending → cancelled
    """

    __tablename__ = "nursing_tasks"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    admission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("admissions.id"),
        nullable=False, index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    task_type: Mapped[NursingTaskType] = mapped_column(
        SAEnum(NursingTaskType, name="nursingtasktype", native_enum=False),
        default=NursingTaskType.other,
        nullable=False,
    )
    priority: Mapped[TaskPriority] = mapped_column(
        SAEnum(TaskPriority, name="nursingtaskpriority", native_enum=False),
        default=TaskPriority.medium,
        nullable=False,
    )
    status: Mapped[NursingTaskStatus] = mapped_column(
        SAEnum(NursingTaskStatus, name="nursingtaskstatus", native_enum=False),
        default=NursingTaskStatus.pending,
        nullable=False,
        index=True,
    )
    due_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    assigned_to: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )


class ShiftHandover(Base, TimestampMixin):
    """A structured SBAR handover note for a ward/shift.

    Lifecycle::

        draft → submitted → acknowledged

    ``ai_assisted`` flags that the draft was seeded by the AI helper — the
    content is always nurse-reviewed before submit (HITL), never auto-saved.
    """

    __tablename__ = "shift_handovers"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    ward_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("wards.id"), nullable=True, index=True
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True, index=True
    )
    shift: Mapped[HandoverShift] = mapped_column(
        SAEnum(HandoverShift, name="handovershift", native_enum=False), nullable=False
    )
    from_nurse_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    to_nurse_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    # SBAR — Situation, Background, Assessment, Recommendation.
    situation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    background: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    assessment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recommendation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[HandoverStatus] = mapped_column(
        SAEnum(HandoverStatus, name="handoverstatus", native_enum=False),
        default=HandoverStatus.draft,
        nullable=False,
        index=True,
    )
    ai_assisted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
