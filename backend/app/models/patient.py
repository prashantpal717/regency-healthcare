from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import Date, DateTime, Enum as SAEnum, ForeignKey, Integer, JSON, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.appointment import Appointment
    from app.models.medication import Medication
    from app.models.record import HealthRecord
    from app.models.report import Report
    from app.models.consent import Consent


class Gender(str, enum.Enum):
    male = "male"
    female = "female"
    other = "other"


class Patient(Base, TimestampMixin):
    __tablename__ = "patients"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String, nullable=False)
    date_of_birth: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    gender: Mapped[Optional[Gender]] = mapped_column(
        SAEnum(Gender, name="gendertype", native_enum=False), nullable=True
    )
    blood_group: Mapped[Optional[str]] = mapped_column(String(5), nullable=True)
    abha_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    conditions: Mapped[list[Any]] = mapped_column(
        JSON, server_default="[]", nullable=False
    )
    allergies: Mapped[list[Any]] = mapped_column(
        JSON, server_default="[]", nullable=False
    )
    emergency_contact: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True
    )
    ai_health_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ai_score_delta: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ai_score_updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    user: Mapped[User] = relationship("User", back_populates="patient", lazy="noload")
    appointments: Mapped[list[Appointment]] = relationship(
        "Appointment", back_populates="patient", lazy="noload"
    )
    vitals: Mapped[list[Vital]] = relationship(
        "Vital", back_populates="patient", lazy="noload"
    )
    medications: Mapped[list[Medication]] = relationship(
        "Medication", back_populates="patient", lazy="noload"
    )
    health_records: Mapped[list[HealthRecord]] = relationship(
        "HealthRecord", back_populates="patient", lazy="noload"
    )
    reports: Mapped[list[Report]] = relationship(
        "Report", back_populates="patient", lazy="noload"
    )
    consents: Mapped[list[Consent]] = relationship(
        "Consent", back_populates="patient", lazy="noload"
    )


class RecordedBy(str, enum.Enum):
    patient = "patient"
    doctor = "doctor"
    nurse = "nurse"


class Vital(Base, TimestampMixin):
    __tablename__ = "vitals"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    bp_systolic: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    bp_diastolic: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    blood_sugar: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    heart_rate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    spo2: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    weight_kg: Mapped[Optional[Decimal]] = mapped_column(
        __import__("sqlalchemy").Numeric(5, 2), nullable=True
    )
    recorded_by: Mapped[Optional[RecordedBy]] = mapped_column(
        SAEnum(RecordedBy, name="recordedbytype", native_enum=False), nullable=True
    )

    patient: Mapped[Patient] = relationship(
        "Patient", back_populates="vitals", lazy="noload"
    )
