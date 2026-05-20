"""Encounter model — a single clinical visit or consultation.

An encounter is created when a patient checks in for an appointment and
closed on discharge or consultation completion.  It serves as the anchor
for all clinical artefacts produced during a visit: consultation notes,
diagnoses, prescriptions, lab orders, and procedure records.

Status lifecycle::

    checked_in → in_consultation → completed
    checked_in → cancelled

The ``patient_visible_summary`` on :class:`ConsultationNote` is the only
note content surfaced to the patient portal — the full note remains
doctor-only.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.patient import Patient
    from app.models.doctor import Doctor
    from app.models.appointment import Appointment


class EncounterStatus(str, enum.Enum):
    checked_in = "checked_in"
    in_consultation = "in_consultation"
    completed = "completed"
    cancelled = "cancelled"


class EncounterType(str, enum.Enum):
    opd = "opd"
    ipd = "ipd"
    emergency = "emergency"
    teleconsult = "teleconsult"


class Encounter(Base, TimestampMixin):
    __tablename__ = "encounters"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=False, index=True
    )
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("appointments.id"), nullable=True
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    encounter_type: Mapped[EncounterType] = mapped_column(
        SAEnum(EncounterType, name="encountertype", native_enum=False), nullable=False
    )
    status: Mapped[EncounterStatus] = mapped_column(
        SAEnum(EncounterStatus, name="encounterstatus", native_enum=False), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    consultation_notes: Mapped[list[ConsultationNote]] = relationship(
        "ConsultationNote", back_populates="encounter", lazy="noload"
    )
    diagnoses: Mapped[list[Diagnosis]] = relationship(
        "Diagnosis", back_populates="encounter", lazy="noload"
    )

    patient: Mapped[Patient] = relationship("Patient", lazy="noload")
    doctor: Mapped[Doctor] = relationship("Doctor", lazy="noload")
    appointment: Mapped[Optional[Appointment]] = relationship("Appointment", lazy="noload")


class ConsultationNote(Base, TimestampMixin):
    __tablename__ = "consultation_notes"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("encounters.id"), nullable=False, index=True
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=False
    )
    full_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    patient_visible_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    chief_complaint: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    encounter: Mapped[Encounter] = relationship(
        "Encounter", back_populates="consultation_notes", lazy="noload"
    )


class Diagnosis(Base, TimestampMixin):
    __tablename__ = "diagnoses"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("encounters.id"), nullable=False, index=True
    )
    icd10_code: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    description_en: Mapped[str] = mapped_column(String, nullable=False)
    description_hi: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    is_primary: Mapped[bool] = mapped_column(default=False, nullable=False)

    encounter: Mapped[Encounter] = relationship(
        "Encounter", back_populates="diagnoses", lazy="noload"
    )
