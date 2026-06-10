"""IPD bed-management & admission models — the in-patient source of truth.

Before Phase 0 the in-patient journey was split across three places:

- **Billing** tracked an episode on a :class:`~app.models.billing_account.BillingAccount`
  tagged ``account_type=ipd`` with a *free-text* bed string.
- **Doctor portal** rendered an in-memory seed list (``_IPD``) with fictional ids.
- **Nurse portal** was UI-only mock data.

This module introduces the real bed-management entities so every portal —
billing, doctor, nurse, front-desk — reads one source of truth for *who is
admitted, under which doctor, in which bed*:

- :class:`Ward`      — a nursing unit inside a hospital (ICU, General, …).
- :class:`Bed`       — a single bookable bed within a ward; carries occupancy.
- :class:`Admission` — one in-patient episode, linking patient ⇄ bed ⇄ doctor,
  and (optionally) the existing :class:`Encounter` + :class:`BillingAccount`.

Conventions:
- **Portable types only** (``sa.Uuid``, ``sa.String`` …) so SQLite tests pass.
- Enums use ``native_enum=False`` (stored VARCHAR) — adding a value needs no
  migration.
- Row mutations are captured by ``AuditMiddleware``; no explicit audit calls.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.hospital import Hospital


class WardType(str, enum.Enum):
    """Clinical category of a nursing unit — drives default monitoring cadence."""

    general = "general"
    icu = "icu"
    private = "private"
    maternity = "maternity"
    emergency = "emergency"
    pediatric = "pediatric"


class BedStatus(str, enum.Enum):
    """Occupancy lifecycle of a single bed.

    ``cleaning`` is the turnover state a bed enters on discharge before it is
    available again — so a bed is never silently re-bookable mid-turnover.
    """

    vacant = "vacant"
    occupied = "occupied"
    cleaning = "cleaning"
    blocked = "blocked"  # out of service (maintenance / infection control)


class AdmissionStatus(str, enum.Enum):
    """Lifecycle of an in-patient episode."""

    admitted = "admitted"
    discharged = "discharged"
    cancelled = "cancelled"


class Ward(Base, TimestampMixin):
    """A nursing unit inside a hospital (e.g. ICU, General Ward 2)."""

    __tablename__ = "wards"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    # Short stable code unique within a hospital (e.g. "ICU", "GW2").
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    name_hi: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    ward_type: Mapped[WardType] = mapped_column(
        SAEnum(WardType, name="wardtype", native_enum=False),
        default=WardType.general,
        nullable=False,
    )
    floor: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    beds: Mapped[list[Bed]] = relationship(
        "Bed", back_populates="ward", lazy="noload"
    )
    hospital: Mapped[Hospital] = relationship("Hospital", lazy="noload")

    __table_args__ = (UniqueConstraint("hospital_id", "code", name="uq_wards_hospital_code"),)


class Bed(Base, TimestampMixin):
    """A single bookable bed within a ward."""

    __tablename__ = "beds"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    ward_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("wards.id"), nullable=False, index=True
    )
    bed_number: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[BedStatus] = mapped_column(
        SAEnum(BedStatus, name="bedstatus", native_enum=False),
        default=BedStatus.vacant,
        nullable=False,
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    ward: Mapped[Ward] = relationship("Ward", back_populates="beds", lazy="noload")

    # A bed number is unique within its ward.
    __table_args__ = (UniqueConstraint("ward_id", "bed_number", name="uq_beds_ward_number"),)


class Admission(Base, TimestampMixin):
    """One in-patient episode — the spine the nurse/doctor/billing portals share.

    Links the patient to a bed and attending doctor for the duration of a stay.
    ``encounter_id`` and ``billing_account_id`` are optional joins to the
    existing clinical-encounter and accrual-billing records, so the admission
    can stand alone (demo) or be fully wired into the OPD/IPD billing flow.

    Lifecycle::

        admitted → discharged
        admitted → cancelled
    """

    __tablename__ = "admissions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True, index=True
    )
    bed_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("beds.id"), nullable=True, index=True
    )
    attending_doctor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True, index=True
    )
    # Optional joins into the existing clinical + billing records.
    encounter_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("encounters.id"), nullable=True
    )
    billing_account_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("billing_accounts.id"), nullable=True
    )
    status: Mapped[AdmissionStatus] = mapped_column(
        SAEnum(AdmissionStatus, name="admissionstatus", native_enum=False),
        default=AdmissionStatus.admitted,
        nullable=False,
        index=True,
    )
    admission_diagnosis: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    admitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    discharged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )

    patient: Mapped["object"] = relationship("Patient", lazy="noload")
    bed: Mapped[Optional[Bed]] = relationship("Bed", lazy="noload")
    attending_doctor: Mapped["object"] = relationship("Doctor", lazy="noload")
