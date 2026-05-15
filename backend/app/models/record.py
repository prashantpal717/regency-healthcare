"""Health record model — discrete clinical events in a patient's history.

Each row captures a single clinical fact (diagnosis, procedure, allergy,
vaccination, or lab result) tied to a patient and optionally to the
doctor who recorded it.  ``RecordType`` determines which section of the
patient portal timeline the record appears in.

This is a *summary* model — it stores titles and descriptions, not raw
documents.  Attached files (PDFs, images) live in the ``Report`` model
instead.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Date, Enum as SAEnum, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.patient import Patient
    from app.models.doctor import Doctor


class RecordType(str, enum.Enum):
    diagnosis = "diagnosis"
    procedure = "procedure"
    allergy = "allergy"
    vaccination = "vaccination"
    lab = "lab"


class HealthRecord(Base, TimestampMixin):
    __tablename__ = "health_records"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    record_type: Mapped[RecordType] = mapped_column(
        SAEnum(RecordType, name="recordtype", native_enum=False), nullable=False
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    recorded_date: Mapped[date] = mapped_column(Date, nullable=False)

    patient: Mapped[Patient] = relationship(
        "Patient", back_populates="health_records", lazy="noload"
    )
    recording_doctor: Mapped[Optional[Doctor]] = relationship(
        "Doctor", foreign_keys=[recorded_by], lazy="noload"
    )
