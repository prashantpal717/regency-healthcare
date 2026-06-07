"""Employee / HR domain models (HR programme S1 — Employee Master).

The :class:`Employee` row is the NABH "employee personal file": one record
per person who works at Regency, linked optionally to a login
:class:`~app.models.user.User` and, for clinicians, to the existing
:class:`~app.models.doctor.Doctor` profile (so doctors are not duplicated).

Org structure is modelled by :class:`Department` (scoped to a hospital
branch) and :class:`Designation` (grade/band). Supporting child tables hold
the employee's documents (:class:`EmployeeDocument`) and professional
registrations/licences (:class:`EmployeeLicense`) — the latter powers the
licence-expiry tracker (healthcare-moat teaser).

PII / DPDP note
---------------
This module deliberately persists **minimised** identifiers: only the last
four digits of Aadhaar and bank account are stored, and PAN is masked on
read in the response schema. Full Aadhaar / bank numbers are never stored in
S1. When payroll filing (S4) needs full numbers, add an encrypted column +
key-management — see ``docs/employee-hr-erp-portal-design.md`` §6/§10.
TODO(prashant): at-rest field encryption for statutory IDs (S4 security task).
"""

from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    ForeignKey,
    Integer,
    String,
    Uuid,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin
from app.models.patient import Gender  # reuse the shared Gender enum

if TYPE_CHECKING:
    from app.models.doctor import Doctor
    from app.models.hospital import Hospital
    from app.models.user import User


class EmploymentType(str, enum.Enum):
    """How the employee is engaged — drives payroll + statutory treatment."""

    full_time = "full_time"
    part_time = "part_time"
    contract = "contract"
    locum = "locum"          # temporary clinical cover (Phase 3 focus)
    consultant = "consultant"
    intern = "intern"


class EmployeeStatus(str, enum.Enum):
    """Lifecycle state of the employee record.

    ``active``/``probation`` are working states; ``exited`` is terminal
    (set alongside ``date_of_exit``). Records are never hard-deleted —
    ``is_active`` + status preserve audit + FK history.
    """

    active = "active"
    probation = "probation"
    on_leave = "on_leave"
    suspended = "suspended"
    exited = "exited"


class LicenseType(str, enum.Enum):
    """Professional registration / licence categories tracked for renewal."""

    nmc = "nmc"                       # National Medical Commission (doctors)
    state_medical_council = "state_medical_council"
    nursing_council = "nursing_council"
    pharmacy_council = "pharmacy_council"
    other = "other"


class LicenseStatus(str, enum.Enum):
    active = "active"
    expiring_soon = "expiring_soon"   # within the alert window
    expired = "expired"
    suspended = "suspended"


class Department(Base, TimestampMixin):
    """An organisational department, scoped to a hospital branch."""

    __tablename__ = "departments"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("hospitals.id"),
        nullable=False,
        index=True,
    )
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    name_hi: Mapped[str | None] = mapped_column(String(120), nullable=True)
    code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    hospital: Mapped[Hospital] = relationship("Hospital", lazy="noload")


class Designation(Base, TimestampMixin):
    """A job title / grade band (e.g. "Staff Nurse", grade N2)."""

    __tablename__ = "designations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    name_hi: Mapped[str | None] = mapped_column(String(120), nullable=True)
    grade: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Employee(Base, TimestampMixin):
    """One row per person employed by Regency — the NABH personal file.

    ``user_id`` links to a login identity (null for not-yet-onboarded staff);
    ``doctor_id`` links to the existing clinician profile so doctors are not
    duplicated. ``reporting_manager_id`` is a self-FK for the org hierarchy.
    """

    __tablename__ = "employees"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Human-facing staff identifier (e.g. "REG-0042"). Unique across the org.
    employee_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)

    # Optional links to login + clinician identities.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True
    )

    # ── Personal ────────────────────────────────────────────────────────
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[Gender | None] = mapped_column(
        SAEnum(Gender, name="gender", native_enum=False), nullable=True
    )
    blood_group: Mapped[str | None] = mapped_column(String(5), nullable=True)
    personal_email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    personal_phone: Mapped[str | None] = mapped_column(String(15), nullable=True)
    emergency_contact: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    # ── Professional / org ──────────────────────────────────────────────
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("departments.id"),
        nullable=True,
        index=True,
    )
    designation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("designations.id"), nullable=True
    )
    reporting_manager_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=True
    )
    employment_type: Mapped[EmploymentType] = mapped_column(
        SAEnum(EmploymentType, name="employmenttype", native_enum=False), nullable=False
    )
    status: Mapped[EmployeeStatus] = mapped_column(
        SAEnum(EmployeeStatus, name="employeestatus", native_enum=False), nullable=False
    )
    date_of_joining: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_of_exit: Mapped[date | None] = mapped_column(Date, nullable=True)
    qualifications: Mapped[list[Any]] = mapped_column(
        JSON, server_default="[]", nullable=False
    )

    # ── Statutory IDs (minimised — see module docstring) ────────────────
    uan: Mapped[str | None] = mapped_column(String(20), nullable=True)          # PF UAN
    esic_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pan: Mapped[str | None] = mapped_column(String(10), nullable=True)          # masked on read
    aadhaar_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)  # last 4 only
    bank_account_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    bank_ifsc: Mapped[str | None] = mapped_column(String(15), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(80), nullable=True)

    # ── Income-tax (S4.1) ───────────────────────────────────────────────
    # "new" (default) or "old" regime; declared 80C-style deductions (paise)
    # only reduce taxable income under the old regime.
    tax_regime: Mapped[str] = mapped_column(String(10), default="new", nullable=False)
    declared_deductions_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # ── Staff health / occupational (NABH HRM.9) ────────────────────────
    immunizations: Mapped[list[Any]] = mapped_column(
        JSON, server_default="[]", nullable=False
    )
    last_health_check: Mapped[date | None] = mapped_column(Date, nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    hospital: Mapped[Hospital] = relationship("Hospital", lazy="noload")
    department: Mapped[Department | None] = relationship("Department", lazy="noload")
    designation: Mapped[Designation | None] = relationship("Designation", lazy="noload")
    user: Mapped[User | None] = relationship("User", lazy="noload")
    doctor: Mapped[Doctor | None] = relationship("Doctor", lazy="noload")
    documents: Mapped[list[EmployeeDocument]] = relationship(
        "EmployeeDocument", back_populates="employee", lazy="noload"
    )
    licenses: Mapped[list[EmployeeLicense]] = relationship(
        "EmployeeLicense", back_populates="employee", lazy="noload"
    )


class EmployeeDocument(Base, TimestampMixin):
    """A document attached to an employee file (stored by reference URL)."""

    __tablename__ = "employee_documents"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("employees.id"),
        nullable=False,
        index=True,
    )
    doc_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    file_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    employee: Mapped[Employee] = relationship("Employee", back_populates="documents", lazy="noload")


class EmployeeLicense(Base, TimestampMixin):
    """A professional registration / licence with an expiry — powers the
    licence-expiry tracker (healthcare-moat teaser)."""

    __tablename__ = "employee_licenses"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("employees.id"),
        nullable=False,
        index=True,
    )
    license_type: Mapped[LicenseType] = mapped_column(
        SAEnum(LicenseType, name="licensetype", native_enum=False), nullable=False
    )
    license_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    issuing_authority: Mapped[str | None] = mapped_column(String(160), nullable=True)
    issued_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    status: Mapped[LicenseStatus] = mapped_column(
        SAEnum(LicenseStatus, name="licensestatus", native_enum=False),
        default=LicenseStatus.active,
        nullable=False,
    )

    employee: Mapped[Employee] = relationship("Employee", back_populates="licenses", lazy="noload")
