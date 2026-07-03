"""Authentication identity model.

A :class:`User` represents *who can log in* — distinct from clinical
identity (:class:`app.models.patient.Patient`) or staff identity
(:class:`app.models.doctor.Doctor`). Every login session is tied to a
single User row; the role determines which application surface they reach
post-auth (patient portal, doctor portal, admin console, etc.).

Lifecycle
---------
1. **First OTP sign-in (patient)** → :func:`auth_service._get_or_create_user`
   inserts a User (role=patient) and a matching Patient row in one txn.
2. **Staff users** are seeded by ``backend/seed.py`` or created out-of-band
   (no public sign-up flow for staff).
3. **Deactivation** sets ``is_active=False`` rather than deleting — protects
   audit trails and foreign-key history.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.patient import Patient
    from app.models.doctor import Doctor


class UserRole(str, enum.Enum):
    """Application role enum — drives JWT claims and route guards.

    Values are lowercase strings for parity with the JWT ``role`` claim.
    """

    patient = "patient"
    doctor = "doctor"
    admin = "admin"
    nurse = "nurse"
    pharmacist = "pharmacist"
    # Pharmacy escalation tier — approves substitutions, FEFO overrides,
    # and reviews flagged validations (drug interactions, dosage caps).
    senior_pharmacist = "senior_pharmacist"
    # Inventory-only role for the smart-inventory dashboard: views stock,
    # near-expiry alerts, and raises purchase requests. Cannot dispense.
    inventory_manager = "inventory_manager"
    # Inventory portal operational roles (general non-drug supply chain).
    # VARCHAR (native_enum=False) → no migration needed. Separation of
    # duties: store_keeper receives/issues/counts stock but cannot approve
    # purchase orders; procurement_officer raises/approves POs + manages
    # vendors but does not receive against its own PO.
    store_keeper = "store_keeper"
    procurement_officer = "procurement_officer"
    # Front-desk / reception staff — registers patients, books/issues tokens,
    # checks patients in, and collects consultation fees. No clinical access.
    # No migration needed: native_enum=False stores as VARCHAR.
    front_desk = "front_desk"
    # Billing & Payments programme roles (Epic E2+). Stored as VARCHAR
    # (native_enum=False) so adding them needs no migration.
    #   cashier      — counter collections + shift/day close
    #   billing_exec — bill assembly, claims, discount requests
    #   finance      — AR, reconciliation, refund/discount approvals, reports
    cashier = "cashier"
    billing_exec = "billing_exec"
    finance = "finance"
    # Lab & Pathology portal roles (M19.11). VARCHAR (native_enum=False) →
    # no migration needed.
    #   lab_technician — accessioning, sample handling, result entry
    #   pathologist    — result validation/sign-out, histopathology
    lab_technician = "lab_technician"
    pathologist = "pathologist"
    # Employee / HR & Workforce ERP portal roles (HR programme S0 — see
    # docs/employee-hr-erp-portal-design.md). VARCHAR (native_enum=False) →
    # no migration needed.
    #   employee      — Employee Self-Service (ESS): own profile, attendance,
    #                   leave, payslips, my-licenses. No admin reach.
    #   hr_manager    — HR admin: employee lifecycle (onboard→exit), leave /
    #                   attendance policy, directory, credentialing review
    #   payroll_admin — salary structures, payroll runs, statutory outputs
    employee = "employee"
    hr_manager = "hr_manager"
    payroll_admin = "payroll_admin"
    # Blood Bank portal roles (Phase 1). VARCHAR (native_enum=False) → no
    # migration needed.
    #   blood_bank_technician — donor registration, collection, separation,
    #                           TTI/typing result entry. Cannot release units.
    #   blood_bank_officer    — HITL screening review/release, deferrals,
    #                           discards, inventory oversight (the safety gate).
    blood_bank_technician = "blood_bank_technician"
    blood_bank_officer = "blood_bank_officer"
    # AI Analytics platform (leadership chat). A dedicated, narrow identity:
    # the analytics agents run under per-domain least-privilege allow-lists,
    # deliberately NOT reusing the broad `admin` role (Phase 0 finding F-4).
    # VARCHAR (native_enum=False) → no migration needed for the value itself;
    # users.role was widened to 32 chars in migration 0060.
    leadership_analytics = "leadership_analytics"
    # Command Centre — monitors the Aria-Voice telephony agent (live calls,
    # history, post-call analytics, agent health). A deliberately narrow ops
    # identity, not reusing broad `admin`. VARCHAR (native_enum=False) → no
    # migration needed ("command_centre" fits the 32-char role column).
    command_centre = "command_centre"
    # IPD portal roles (in-patient operational layer — the admission /
    # bed-ops / discharge portal, distinct from the clinical Nurse portal).
    # VARCHAR (native_enum=False) → no migration needed.
    #   ipd_coordinator — full IPD portal: admissions desk, bed board,
    #                     transfers, discharge machine, reports.
    #   housekeeping    — turnover queue only (mark bed-cleaning tasks
    #                     in-progress/done); no admission/clinical reach.
    ipd_coordinator = "ipd_coordinator"
    housekeeping = "housekeeping"


class User(Base, TimestampMixin):
    """One row per identity that can authenticate against the platform.

    Attributes:
        id: UUID primary key (Python-side default).
        mobile: 10-digit Indian mobile number, unique. Used as the OTP target.
        role: One of :class:`UserRole` — controls which portal the user
            lands on after login.
        is_active: Soft-disable flag. Inactive users can't sign in but
            their FKs (audit logs, notes) remain intact.
        last_login_at: Stamped on every successful OTP verify. Useful for
            session-staleness UI and dormant-account reports.

    Relationships:
        patient: Optional 1:1 → :class:`Patient`. Populated for role=patient.
        doctor:  Optional 1:1 → :class:`Doctor`.  Populated for role=doctor.

        Both are ``lazy="noload"`` — load explicitly with ``selectinload``
        when you actually need them, otherwise pay nothing.
    """

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Nullable so staff rows (doctors, admin, pharmacist, nurse) don't have
    # to carry a placeholder phone number. Patient registration still
    # demands a real mobile at the schema layer.
    mobile: Mapped[Optional[str]] = mapped_column(String(15), unique=True, nullable=True)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="userrole", native_enum=False), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Bcrypt hash of the patient's password. Optional because staff accounts
    # seeded before this column existed may still rely on the legacy
    # username/password flow in `mocks/handlers/doctor.ts`. Patient accounts
    # created from 0003 onwards always carry a hash (default seed value: "1234").
    password_hash: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # Optional patient e-mail captured at registration. Not used for login
    # (mobile is the identifier) but useful for receipts, lab report alerts,
    # and ABDM linkage later.
    email: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    patient: Mapped[Optional[Patient]] = relationship(
        "Patient", back_populates="user", uselist=False, lazy="noload"
    )
    doctor: Mapped[Optional[Doctor]] = relationship(
        "Doctor", back_populates="user", uselist=False, lazy="noload"
    )
