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
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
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
    pending = "pending"
    dispensing = "dispensing"
    ready = "ready"
    collected = "collected"


class RefillStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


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
