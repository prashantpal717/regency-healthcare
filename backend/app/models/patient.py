"""ORM models for patients and their vital-sign readings.

A :class:`Patient` is the clinical profile attached 1:1 to a :class:`User`
(see :mod:`app.models.user`). The User row carries auth identity (mobile,
role, last login); the Patient row carries clinical context (DOB, allergies,
conditions, AI health score, related encounters).

Why two tables?
    Auth identity and clinical identity have different lifecycles. Staff
    accounts share the same ``users`` table but have no Patient row. A
    Patient may also exist without an active User in legacy migrations.

Relationships
-------------
- ``Patient.user``         → 1:1 ``User`` (back_populates ``patient``).
- ``Patient.appointments`` → 1:N ``Appointment``.
- ``Patient.vitals``       → 1:N ``Vital`` (chronological readings).
- ``Patient.medications``  → 1:N ``Medication``.
- ``Patient.health_records``/``reports``/``consents`` — see respective modules.

Portable types
--------------
This module sticks to ``sa.Uuid``, ``sa.JSON``, ``sa.String``, ``sa.Numeric``
so the same models work on both SQLite (dev) and Postgres (prod). Avoid
``sqlalchemy.dialects.postgresql.*`` here.
"""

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
    """Patient-reported gender. ``other`` is a deliberate non-binary catch-all."""

    male = "male"
    female = "female"
    other = "other"


class Patient(Base, TimestampMixin):
    """Clinical profile for a patient.

    One row per onboarded patient. Created automatically on first OTP
    sign-in by :func:`app.services.auth_service._get_or_create_user`.

    Attributes:
        id: UUID primary key (Python-side default).
        user_id: FK → ``users.id``. Unique 1:1 from the auth side.
        full_name: Display name. Initially ``"Patient {last 4 of mobile}"``;
            updated through the profile screen.
        date_of_birth: Optional. Drives age computation and AI prompts.
        gender: One of :class:`Gender`.
        blood_group: Free-form short code (``A+``, ``O-``, etc.).
        abha_id: Optional ABHA / ABDM health identifier (out of MVP scope
            but kept on the model for forward compatibility).
        conditions: JSON list of chronic-condition strings.
        allergies: JSON list of allergen strings.
        emergency_contact: JSON ``{name, relation, phone}`` (free-form).
        ai_health_score: 0-100 score produced by the AI summary task.
        ai_score_delta: Score change since the last update.
        ai_score_updated_at: When the score was last recomputed.
    """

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
    """Who entered this vitals reading — drives audit / trust display."""

    patient = "patient"   # self-recorded via the portal
    doctor = "doctor"     # captured during consult
    nurse = "nurse"       # taken at intake / ward


class Vital(Base, TimestampMixin):
    """Single point-in-time vital-signs reading for a patient.

    Each numeric field is independently optional so partial readings (e.g.
    a home BP cuff entry without SpO₂) can be stored without sentinel
    values. Use :class:`RecordedBy` to differentiate self-reports from
    clinical recordings.
    """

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
