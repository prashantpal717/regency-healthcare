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
    Integer,
    String,
    Text,
    UniqueConstraint,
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


class MARStatus(str, enum.Enum):
    """Status of a single scheduled medication dose."""

    due = "due"
    given = "given"
    held = "held"
    missed = "missed"


class CarePlanCategory(str, enum.Enum):
    goal = "goal"
    intervention = "intervention"
    observation = "observation"
    education = "education"


class CarePlanStatus(str, enum.Enum):
    open = "open"
    met = "met"
    cancelled = "cancelled"


class IOKind(str, enum.Enum):
    intake = "intake"
    output = "output"


class EscalationSeverity(str, enum.Enum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class EscalationStatus(str, enum.Enum):
    open = "open"
    acknowledged = "acknowledged"
    resolved = "resolved"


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


class MedicationAdministration(Base, TimestampMixin):
    """One scheduled medication dose on a patient's MAR.

    Generated from the patient's active :class:`~app.models.medication.Medication`
    rows (the clinical source of truth) for a given day, then signed off by a
    nurse — closing the dispensed → administered gap.

    Lifecycle::

        due → given
        due → held    (requires a reason)
        due → missed  (requires a reason)

    Idempotency: a row is unique per ``(medication_id, scheduled_at)`` so
    re-generating a day's schedule never duplicates doses.
    """

    __tablename__ = "medication_administrations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    admission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("admissions.id"),
        nullable=False, index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"),
        nullable=False, index=True,
    )
    medication_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("medications.id"),
        nullable=False, index=True,
    )
    # Denormalised so the MAR renders without re-joining (and survives a med edit).
    drug_name: Mapped[str] = mapped_column(String(200), nullable=False)
    dose: Mapped[str] = mapped_column(String(80), nullable=False)
    route: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    status: Mapped[MARStatus] = mapped_column(
        SAEnum(MARStatus, name="marstatus", native_enum=False),
        default=MARStatus.due,
        nullable=False,
        index=True,
    )
    administered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    given_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    # Required when status is held/missed (enforced in the service layer).
    reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)

    __table_args__ = (
        UniqueConstraint("medication_id", "scheduled_at", name="uq_mar_med_slot"),
    )


class CarePlanItem(Base, TimestampMixin):
    """One line of a patient's nursing care plan (a goal / intervention checklist)."""

    __tablename__ = "care_plan_items"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    admission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("admissions.id"),
        nullable=False, index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"),
        nullable=False, index=True,
    )
    category: Mapped[CarePlanCategory] = mapped_column(
        SAEnum(CarePlanCategory, name="careplancategory", native_enum=False),
        default=CarePlanCategory.intervention,
        nullable=False,
    )
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[CarePlanStatus] = mapped_column(
        SAEnum(CarePlanStatus, name="careplanstatus", native_enum=False),
        default=CarePlanStatus.open,
        nullable=False,
        index=True,
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    met_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class IntakeOutputEvent(Base, TimestampMixin):
    """A single fluid intake or output measurement (ml) for I/O charting."""

    __tablename__ = "intake_output_events"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    admission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("admissions.id"),
        nullable=False, index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"),
        nullable=False, index=True,
    )
    kind: Mapped[IOKind] = mapped_column(
        SAEnum(IOKind, name="iokind", native_enum=False), nullable=False, index=True
    )
    # Free-form sub-type: oral / iv / urine / drain / emesis / ngt / other.
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    volume_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    recorded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)


class ClinicalEscalation(Base, TimestampMixin):
    """A nurse-raised escalation to the attending doctor (e.g. vitals breach).

    Lifecycle::

        open → acknowledged → resolved
    """

    __tablename__ = "clinical_escalations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    admission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("admissions.id"),
        nullable=False, index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"),
        nullable=False, index=True,
    )
    attending_doctor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    severity: Mapped[EscalationSeverity] = mapped_column(
        SAEnum(EscalationSeverity, name="escalationseverity", native_enum=False),
        default=EscalationSeverity.medium,
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    # Snapshot of the vitals that triggered the escalation (for the doctor).
    vitals_summary: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[EscalationStatus] = mapped_column(
        SAEnum(EscalationStatus, name="escalationstatus", native_enum=False),
        default=EscalationStatus.open,
        nullable=False,
        index=True,
    )
    raised_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    acknowledged_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
