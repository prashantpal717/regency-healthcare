"""Medication model — active and historical prescriptions for a patient.

Each row tracks a single drug prescribed to a patient, including dosage,
frequency, food requirement, validity window, and refill status.  The
``status`` enum (active / stopped / completed) determines whether the
drug appears in the patient's current medication list or visit history.

``generic_name`` is optional — when populated, the drug interaction
checker can match on generic names for more accurate results.

The ``prescribed_by`` FK is nullable because legacy/seeded data may not
have a linked doctor.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, Date, Enum as SAEnum, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.patient import Patient
    from app.models.doctor import Doctor


class MedicationStatus(str, enum.Enum):
    active = "active"
    stopped = "stopped"
    completed = "completed"


class Medication(Base, TimestampMixin):
    __tablename__ = "medications"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    prescribed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    generic_name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    dose: Mapped[str] = mapped_column(String, nullable=False)
    frequency: Mapped[str] = mapped_column(String, nullable=False)
    with_food: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[MedicationStatus] = mapped_column(
        SAEnum(MedicationStatus, name="medicationstatus", native_enum=False), nullable=False
    )
    refill_due: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    prescribed_at: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    patient: Mapped[Patient] = relationship(
        "Patient", back_populates="medications", lazy="noload"
    )
    prescribing_doctor: Mapped[Optional[Doctor]] = relationship(
        "Doctor", foreign_keys=[prescribed_by], lazy="noload"
    )
