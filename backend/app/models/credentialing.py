"""Credentialing & Privileging models (HR programme P3.S1 — healthcare moat).

This is the NABH HRM differentiator no Indian HRMS bundles with payroll +
rostering. It models the three NABH credentialing/privileging artefacts:

1. :class:`ClinicalPrivilege` — the *catalogue* of grantable clinical
   privileges (e.g. "Perform appendectomy", "ICU ventilator management"),
   optionally scoped to a department / specialty.
2. :class:`CredentialingRecord` — one verification *dossier* per clinician:
   their qualifications + registration verified against the primary source,
   with a periodic re-verification date (``valid_until``).
3. :class:`PrivilegeGrant` — the link between an employee and a privilege,
   carrying the grant lifecycle.

Human-in-the-loop (root ``CLAUDE.md`` rule #2)
----------------------------------------------
Privileges are **never** auto-granted. A grant is *requested*, then an HR
manager / medical director explicitly **grants or denies** it, and a grant is
only permitted when the clinician holds a *current* ``verified`` credentialing
record. Every transition is written to ``audit_logs`` by the service layer.

All columns use portable SQLAlchemy 2 types (no Postgres dialect imports) so
the SQLite test path keeps working.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    String,
    Uuid,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.employee import Department, Employee
    from app.models.specialty import Specialty


class PrivilegeCategory(str, enum.Enum):
    """Coarse grouping of a clinical privilege (NABH credentialing scope)."""

    admission = "admission"        # admit / manage in-patients
    surgical = "surgical"          # operative procedures
    procedural = "procedural"      # bedside / OPD procedures
    prescribing = "prescribing"    # high-risk medication authority
    diagnostic = "diagnostic"      # interpret / report investigations
    anaesthesia = "anaesthesia"
    other = "other"


class CredentialingStatus(str, enum.Enum):
    """Lifecycle of a clinician's credentialing dossier.

    ``draft`` → opened, evidence being gathered.
    ``under_review`` → submitted for medical-director / HR verification.
    ``verified`` → primary-source verified; privileges may now be granted.
    ``rejected`` → failed verification (terminal until re-opened).
    ``expired`` → past ``valid_until``; re-verification required.
    """

    draft = "draft"
    under_review = "under_review"
    verified = "verified"
    rejected = "rejected"
    expired = "expired"


class GrantStatus(str, enum.Enum):
    """Lifecycle of a single privilege grant (the HITL accept/reject gate)."""

    requested = "requested"
    granted = "granted"
    denied = "denied"
    revoked = "revoked"
    expired = "expired"


class ClinicalPrivilege(Base, TimestampMixin):
    """A grantable clinical privilege in the catalogue.

    Optionally scoped to a ``department`` and/or ``specialty`` so the review
    queue can filter "privileges relevant to this clinician's unit".
    """

    __tablename__ = "clinical_privileges"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Stable human-facing code, unique across the org (e.g. "SURG-APPEND").
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_hi: Mapped[str | None] = mapped_column(String(160), nullable=True)
    category: Mapped[PrivilegeCategory] = mapped_column(
        SAEnum(PrivilegeCategory, name="privilegecategory", native_enum=False), nullable=False
    )
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("departments.id"), nullable=True
    )
    specialty_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("specialties.id"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    department: Mapped[Department | None] = relationship("Department", lazy="noload")
    specialty: Mapped[Specialty | None] = relationship("Specialty", lazy="noload")


class CredentialingRecord(Base, TimestampMixin):
    """A clinician's credentialing dossier — verified, periodically renewed.

    ``valid_until`` drives the periodic re-verification cycle (NABH requires
    credentials be re-verified at defined intervals). ``reviewed_by`` /
    ``reviewed_at`` capture the human sign-off (HITL).
    """

    __tablename__ = "credentialing_records"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("employees.id"),
        nullable=False,
        index=True,
    )
    status: Mapped[CredentialingStatus] = mapped_column(
        SAEnum(CredentialingStatus, name="credentialingstatus", native_enum=False),
        default=CredentialingStatus.draft,
        nullable=False,
    )
    # Snapshot of the qualifications/registrations checked at this cycle.
    verified_qualifications: Mapped[list[Any]] = mapped_column(
        JSON, server_default="[]", nullable=False
    )
    # Whether registration was confirmed against the issuing council (NABH).
    primary_source_verified: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)

    employee: Mapped[Employee] = relationship("Employee", lazy="noload")


class PrivilegeGrant(Base, TimestampMixin):
    """A request/grant of one clinical privilege to one employee.

    The grant only becomes effective when an authoriser sets ``granted``; the
    service enforces that the employee holds a current ``verified``
    credentialing record before allowing it.
    """

    __tablename__ = "privilege_grants"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("employees.id"),
        nullable=False,
        index=True,
    )
    privilege_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("clinical_privileges.id"),
        nullable=False,
        index=True,
    )
    status: Mapped[GrantStatus] = mapped_column(
        SAEnum(GrantStatus, name="grantstatus", native_enum=False),
        default=GrantStatus.requested,
        nullable=False,
    )
    # Optional free-form scope/restrictions captured at grant time (e.g.
    # "supervised only", "elective cases").
    scope: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    granted_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    employee: Mapped[Employee] = relationship("Employee", lazy="noload")
    privilege: Mapped[ClinicalPrivilege] = relationship("ClinicalPrivilege", lazy="noload")
