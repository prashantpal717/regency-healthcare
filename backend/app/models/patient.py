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

from sqlalchemy import Boolean, Date, DateTime, Enum as SAEnum, ForeignKey, Integer, JSON, String, Uuid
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
    # Nullable from the caregiver subsystem onward — dependents added by
    # a caregiver are stored as Patient rows but typically don't own a
    # User account of their own (minors especially). ``auth_service``
    # still enforces 1:1 for self-Patients via "oldest Patient wins"
    # semantics; see caregiver_service.add_dependent for the prevention
    # of accidental sharing.
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True, index=True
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
    # Pharmacy-priority triage tags consumed by the queue scoring engine
    # (see app/services/pharmacy_service._compute_priority_score). A JSON
    # array of short strings — supported values today:
    #   "senior_citizen"   → +50 priority points
    #   "pediatric"        → +75
    #   "post_surgery"     → +200
    #   "immunocompromised" → +120
    # Free-form so the demo can extend without a migration; the scoring
    # function ignores unknown tags.
    patient_flags: Mapped[list[Any]] = mapped_column(
        JSON, server_default="[]", nullable=False
    )
    ai_health_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ai_score_delta: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ai_score_updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Latest 80–110 word personalised AI summary produced by the
    # LangGraph pipeline in `app/ai/health_insights/`. Nullable because
    # a brand-new patient hasn't had the model run yet.
    ai_summary: Mapped[Optional[str]] = mapped_column(__import__("sqlalchemy").Text, nullable=True)

    # ── Postal address (Indian format) — added 2026-05 ────────────────
    # Discrete columns instead of a single JSON blob so we can filter
    # patients by city/pincode for facility routing + analytics. All
    # nullable because legacy rows (and Aria-guest bookings) won't have
    # an address; the registration form makes them all optional except
    # for city + pincode which it enforces client-side.
    address_line1: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    address_line2: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    landmark:      Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    city:          Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    district:      Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    state:         Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    country:       Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    pincode:       Mapped[Optional[str]] = mapped_column(String(10), nullable=True)

    # ── DPDP Act 2023 / IT Act 2000 compliant consents ────────────────
    # Each flag is paired with a timestamp so we can prove WHEN consent
    # was captured (DPDP §6 — consent must be auditable). The version
    # column pins the exact policy text that was shown so a future
    # "show me what I agreed to" request can render the correct copy.
    consent_data_processing:    Mapped[bool]              = mapped_column(Boolean, default=False, nullable=False)
    consent_data_processing_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_marketing:          Mapped[Optional[bool]]    = mapped_column(Boolean, nullable=True, default=False)
    consent_marketing_at:       Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_abdm_sharing:       Mapped[Optional[bool]]    = mapped_column(Boolean, nullable=True, default=False)
    consent_abdm_sharing_at:    Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_policy_version:     Mapped[Optional[str]]     = mapped_column(String(20), nullable=True)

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
    # Body temperature in Celsius (canonical clinical unit). The nurse UI
    # captures °F and converts on write; the doctor canvas reads this directly.
    temperature_c: Mapped[Optional[Decimal]] = mapped_column(
        __import__("sqlalchemy").Numeric(4, 1), nullable=True
    )
    # Free-text bedside observation accompanying the reading (nurse notes).
    notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    recorded_by: Mapped[Optional[RecordedBy]] = mapped_column(
        SAEnum(RecordedBy, name="recordedbytype", native_enum=False), nullable=True
    )

    patient: Mapped[Patient] = relationship(
        "Patient", back_populates="vitals", lazy="noload"
    )
