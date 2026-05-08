from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Date, Enum as SAEnum, ForeignKey, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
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
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    record_type: Mapped[RecordType] = mapped_column(
        SAEnum(RecordType, name="recordtype"), nullable=False
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctors.id"), nullable=True
    )
    recorded_date: Mapped[date] = mapped_column(Date, nullable=False)

    patient: Mapped[Patient] = relationship(
        "Patient", back_populates="health_records", lazy="noload"
    )
    recording_doctor: Mapped[Optional[Doctor]] = relationship(
        "Doctor", foreign_keys=[recorded_by], lazy="noload"
    )
