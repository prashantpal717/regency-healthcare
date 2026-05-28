"""Prescription models — digital prescription lifecycle.

A :class:`Prescription` is a doctor-created medication order containing
one or more :class:`PrescriptionItem` rows.  When a prescription is
created, a :class:`PrescriptionFulfillment` record is auto-created in
the pharmacy queue.

Patients can request refills via :class:`RefillRequest`, which requires
doctor approval before a new fulfillment cycle begins.

Prescription status lifecycle::

    draft → active → expired
    draft → cancelled

Fulfillment status lifecycle::

    pending → dispensing → ready → collected

Refill request lifecycle::

    pending → approved → active (new fulfillment)
    pending → rejected
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.patient import Patient
    from app.models.doctor import Doctor
    from app.models.encounter import Encounter


class PrescriptionStatus(str, enum.Enum):
    draft = "draft"
    active = "active"
    expired = "expired"
    cancelled = "cancelled"


class FulfillmentStatus(str, enum.Enum):
    """Pharmacy-fulfilment lifecycle.

    The original four values (``pending → dispensing → ready → collected``)
    are kept for backward compat with existing seed data and the legacy
    pharmacy UI. The pharmacy-MVP workflow adds five more so the queue
    can express the spec's richer lane lifecycle::

        queued        — validated, in priority queue, waiting for a pharmacist
        validated     — validation pipeline passed but not yet lane-assigned
                         (transient; usually goes straight to queued)
        flagged       — validation tripped a non-critical rule → senior review
        in_preparation — pharmacist picked the order, dispensing in progress
        quality_check — items dispensed, awaiting final cross-check + invoice
        cancelled     — order rejected or aborted before completion

    See ``app/services/pharmacy_service.py`` for the legal transitions.
    """

    # ── Legacy (do not remove) ────────────────────────────────────────
    pending = "pending"
    dispensing = "dispensing"
    ready = "ready"
    collected = "collected"
    # ── Pharmacy-MVP additions ────────────────────────────────────────
    queued = "queued"
    validated = "validated"
    flagged = "flagged"
    in_preparation = "in_preparation"
    quality_check = "quality_check"
    cancelled = "cancelled"


class RefillStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class ValidationStatus(str, enum.Enum):
    """Outcome of the pharmacy validation pipeline (F2).

    Populated by ``pharmacy_service.validate_fulfillment`` when an order
    enters the queue. Distinct from :class:`FulfillmentStatus` because a
    validated order can still be ``flagged`` (proceed with senior review)
    or ``invalid`` (block + notify doctor).
    """

    pending = "pending"      # not yet validated
    passed = "passed"        # all checks green
    warned = "warned"        # non-blocking warnings, proceed
    flagged = "flagged"      # blocking; senior pharmacist must review
    invalid = "invalid"      # critical fail; rejected back to doctor


class Prescription(Base, TimestampMixin):
    __tablename__ = "prescriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=False
    )
    encounter_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("encounters.id"), nullable=True
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    status: Mapped[PrescriptionStatus] = mapped_column(
        SAEnum(PrescriptionStatus, name="prescriptionstatus", native_enum=False), nullable=False
    )
    refills_remaining: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    valid_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    prescribed_at: Mapped[date] = mapped_column(Date, nullable=False)

    items: Mapped[list[PrescriptionItem]] = relationship(
        "PrescriptionItem", back_populates="prescription", lazy="noload"
    )
    fulfillments: Mapped[list[PrescriptionFulfillment]] = relationship(
        "PrescriptionFulfillment", back_populates="prescription", lazy="noload"
    )
    refill_requests: Mapped[list[RefillRequest]] = relationship(
        "RefillRequest", back_populates="prescription", lazy="noload"
    )

    patient: Mapped[Patient] = relationship("Patient", lazy="noload")
    doctor: Mapped[Doctor] = relationship("Doctor", lazy="noload")


class PrescriptionItem(Base, TimestampMixin):
    __tablename__ = "prescription_items"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    prescription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("prescriptions.id"), nullable=False, index=True
    )
    drug_name: Mapped[str] = mapped_column(String, nullable=False)
    generic_name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    dosage: Mapped[str] = mapped_column(String, nullable=False)
    frequency: Mapped[str] = mapped_column(String, nullable=False)
    duration_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    route: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    with_food: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    instructions_en: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    instructions_hi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    prescription: Mapped[Prescription] = relationship(
        "Prescription", back_populates="items", lazy="noload"
    )


class PrescriptionFulfillment(Base, TimestampMixin):
    """Pharmacy-side state for one prescription.

    Auto-created when a doctor finalises a prescription (see
    ``prescription_service.create_prescription``). The pharmacy MVP layer
    (B1-B4 work) added the lane/priority/SLA columns below — older
    columns above the divider stay backward-compatible with the legacy
    flat-queue UI and the doctor portal's create hook.

    Status state machine
    --------------------
    Legacy path (still works)::

        pending → dispensing → ready → collected

    New pharmacy-MVP path::

        pending → validated → queued        (validation passed)
                            → flagged       (validation warned)
        queued → in_preparation → quality_check → ready → collected
                                                       → cancelled
    """

    __tablename__ = "prescription_fulfillments"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    prescription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("prescriptions.id"), nullable=False, index=True
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    status: Mapped[FulfillmentStatus] = mapped_column(
        SAEnum(FulfillmentStatus, name="fulfillmentstatus", native_enum=False), nullable=False
    )
    dispensed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    dispensed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    collected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # ── Pharmacy-MVP additions ────────────────────────────────────────
    # Priority lane the queue dashboard buckets this fulfillment into.
    # Nullable for backward-compat with rows seeded before the lane
    # concept existed; the pharmacy service treats NULL as "P3 OPD".
    lane: Mapped[Optional[str]] = mapped_column(String(4), nullable=True, index=True)
    # Computed score used to sort within a lane. Higher = more urgent.
    # Formula: lane_base + elapsed_seconds_bonus + patient_flag_bonus.
    # Recomputed by the queue endpoint on every poll (cheap; bounded
    # by lane size which is tiny in practice).
    priority_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Hard true/false on whether this is an EMERGENCY-typed order. When
    # true, lane is locked to P1, priority_score is forced to 99999, and
    # the dispense screen renders the red SLA timer.
    is_emergency: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Per-lane SLA target in seconds (300 P1, 1200 P2, 2700 P3). Stored on
    # the row so a future tweak to SLA defaults doesn't retroactively
    # mark old orders breached.
    sla_target_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=2700)

    # Timestamps for each state transition — drive the patient tracking
    # timeline (F4) and the audit trail (F10). All nullable so a row
    # mid-flight still validates.
    queued_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    validated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    picked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    quality_check_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    ready_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Validation pipeline output. ``validation_status`` is the headline
    # outcome; ``validation_findings`` is a JSON array of
    # {step, result, message_en, message_hi} dicts the UI renders as the
    # check-by-check list (F2 wow moment).
    validation_status: Mapped[ValidationStatus] = mapped_column(
        SAEnum(ValidationStatus, name="validationstatus", native_enum=False),
        nullable=False,
        default=ValidationStatus.pending,
    )
    validation_findings: Mapped[list[Any]] = mapped_column(
        JSON, server_default="[]", nullable=False
    )
    flagged_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    senior_review_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    # Free-text cancellation reason, captured when status → cancelled.
    cancellation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    prescription: Mapped[Prescription] = relationship(
        "Prescription", back_populates="fulfillments", lazy="noload"
    )


class RefillRequest(Base, TimestampMixin):
    __tablename__ = "refill_requests"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    prescription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("prescriptions.id"), nullable=False, index=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    status: Mapped[RefillStatus] = mapped_column(
        SAEnum(RefillStatus, name="refillstatus", native_enum=False), nullable=False
    )
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    prescription: Mapped[Prescription] = relationship(
        "Prescription", back_populates="refill_requests", lazy="noload"
    )
    patient: Mapped[Patient] = relationship("Patient", lazy="noload")
