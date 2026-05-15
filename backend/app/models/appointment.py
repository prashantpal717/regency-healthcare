"""Appointment model — the core scheduling entity.

An appointment ties a patient to a doctor at a specific slot, date, and
time.  It carries a ``type`` (OPD / teleconsult / emergency) and a
``status`` that advances through a simple state machine::

    confirmed → completed
    confirmed → cancelled
    confirmed → no_show

The ``chief_complaint`` is free-text entered by the patient at booking
time and surfaced in the doctor's queue card.

Relationships fan out to the slot that was reserved, the hospital where
the visit takes place, any SOAP notes written during the encounter, and
lab/medical reports attached afterwards.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, time
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Date, Enum as SAEnum, ForeignKey, Text, Time, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.patient import Patient
    from app.models.doctor import Doctor
    from app.models.slot import Slot
    from app.models.hospital import Hospital
    from app.models.soap_note import SOAPNote
    from app.models.report import Report


class AppointmentType(str, enum.Enum):
    opd = "opd"
    teleconsult = "teleconsult"
    emergency = "emergency"


class AppointmentStatus(str, enum.Enum):
    confirmed = "confirmed"
    completed = "completed"
    cancelled = "cancelled"
    no_show = "no_show"


class Appointment(Base, TimestampMixin):
    __tablename__ = "appointments"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=False, index=True
    )
    slot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("slots.id"), nullable=False
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False
    )
    type: Mapped[AppointmentType] = mapped_column(
        SAEnum(AppointmentType, name="appointmenttype", native_enum=False), nullable=False
    )
    status: Mapped[AppointmentStatus] = mapped_column(
        SAEnum(AppointmentStatus, name="appointmentstatus", native_enum=False), nullable=False
    )
    chief_complaint: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    appointment_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    appointment_time: Mapped[time] = mapped_column(Time, nullable=False)

    patient: Mapped[Patient] = relationship(
        "Patient", back_populates="appointments", lazy="noload"
    )
    doctor: Mapped[Doctor] = relationship(
        "Doctor", back_populates="appointments", lazy="noload"
    )
    slot: Mapped[Slot] = relationship(
        "Slot", foreign_keys=[slot_id], back_populates=None, lazy="noload"
    )
    hospital: Mapped[Hospital] = relationship("Hospital", lazy="noload")
    soap_notes: Mapped[list[SOAPNote]] = relationship(
        "SOAPNote", back_populates="appointment", lazy="noload"
    )
    reports: Mapped[list[Report]] = relationship(
        "Report", back_populates="appointment", lazy="noload"
    )
