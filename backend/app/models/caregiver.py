"""ORM models for the Caregiver subsystem.

Dependents reuse the existing :class:`app.models.patient.Patient` table
(see Architecture.md §19 and migration 0009 for the rationale). The
caregiver-specific state lives in three new tables:

* :class:`CaregiverProfile`            — 1:1 with ``User``, lazily created
  on first "Manage a Dependent" click.
* :class:`CaregiverRelationship`       — many-to-many between caregivers
  and their dependents, carries the 9 permission flags + DPDP consent
  fields + status enum.
* :class:`CaregiverAuditLog`           — append-only log of every action
  a caregiver takes against a dependent's record.
* :class:`DependentLinkedDevice`       — per-dependent phone numbers for
  OTP routing + reminders.

All relationships are ``lazy="noload"`` — load explicitly with
``selectinload()`` in the service layer when joins are actually needed,
otherwise pay nothing on the wire.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.patient import Patient


# ── Enums (string-valued for portable Pydantic serialisation) ────────────


class CaregiverRelationshipType(str, enum.Enum):
    """High-level guardianship category — drives default permission preset
    and the verification requirements per §3.2 of the spec."""
    parent_of_minor      = "parent_of_minor"
    guardian_of_minor    = "guardian_of_minor"
    adult_child_of_elder = "adult_child_of_elder"
    legal_guardian       = "legal_guardian"
    spouse_caregiver     = "spouse_caregiver"


class RelationshipStatus(str, enum.Enum):
    """Lifecycle of a single caregiver↔dependent link."""
    pending_consent  = "pending_consent"
    active           = "active"
    suspended        = "suspended"
    revoked          = "revoked"
    expired          = "expired"
    pending_review   = "pending_review"


class DeviceType(str, enum.Enum):
    mobile_primary   = "mobile_primary"
    mobile_secondary = "mobile_secondary"


# ── Models ───────────────────────────────────────────────────────────────


class CaregiverProfile(Base, TimestampMixin):
    """Marker row that flips a ``User`` into "is a caregiver" mode.

    Kept as a separate table (rather than a flag on ``User``) so the
    caregiver-specific columns (max dependents, agreement version)
    don't bloat the auth model and so adding a caregiver-only feature
    later is a one-column ALTER rather than a contentious schema debate.
    """

    __tablename__ = "caregiver_profiles"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, unique=True, index=True,
    )
    is_caregiver:           Mapped[bool] = mapped_column(Boolean, default=True,  nullable=False)
    caregiver_verified:     Mapped[bool] = mapped_column(Boolean, default=True,  nullable=False)
    caregiver_verified_at:  Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    max_dependents_allowed: Mapped[int]  = mapped_column(Integer, default=5,     nullable=False)
    # Pinned version of the caregiver agreement shown at onboarding —
    # bumped whenever we change the responsibilities text.
    agreement_version:      Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    user: Mapped[User] = relationship("User", lazy="noload")
    relationships: Mapped[list[CaregiverRelationship]] = relationship(
        "CaregiverRelationship",
        back_populates="caregiver_profile",
        lazy="noload",
        cascade="all, delete-orphan",
    )


class CaregiverRelationship(Base, TimestampMixin):
    """One caregiver ↔ one dependent link.

    Permissions are 9 independent booleans (not a bitmask) so we can
    add a new flag later without breaking existing rows or query syntax.
    The DPDP consent fields are intentionally on this row (not on a
    separate consent table) because a relationship IS the consent —
    revoking it withdraws consent; the timestamp + IP + method are
    the audit trail.
    """

    __tablename__ = "caregiver_relationships"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    caregiver_profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("caregiver_profiles.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    dependent_patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    relationship_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status:            Mapped[str] = mapped_column(String(30), nullable=False, default=RelationshipStatus.pending_consent.value)

    # ── Consent fields (DPDP) ──────────────────────────────────────────
    consent_requested_at:    Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_granted_at:      Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_token:           Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    consent_ip_address:      Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    consent_method:          Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    consent_policy_version:  Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    # ── Proof-of-relationship document (URL stub for MVP) ─────────────
    proof_document_url:      Mapped[Optional[str]]  = mapped_column(String(500), nullable=True)
    proof_document_type:     Mapped[Optional[str]]  = mapped_column(String(100), nullable=True)
    proof_verified_by_admin: Mapped[bool]           = mapped_column(Boolean, default=False, nullable=False)
    proof_verified_at:       Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # ── 9 permission flags ────────────────────────────────────────────
    can_view_records:       Mapped[bool] = mapped_column(Boolean, default=True,  nullable=False)
    can_book_appointments:  Mapped[bool] = mapped_column(Boolean, default=True,  nullable=False)
    can_manage_medications: Mapped[bool] = mapped_column(Boolean, default=True,  nullable=False)
    can_manage_devices:     Mapped[bool] = mapped_column(Boolean, default=True,  nullable=False)
    can_view_billing:       Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    can_download_reports:   Mapped[bool] = mapped_column(Boolean, default=True,  nullable=False)
    can_share_records:      Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    can_update_profile:     Mapped[bool] = mapped_column(Boolean, default=True,  nullable=False)
    can_link_abha:          Mapped[bool] = mapped_column(Boolean, default=True,  nullable=False)

    expires_at:      Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_renewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    admin_notes:     Mapped[Optional[str]]      = mapped_column(String(2000), nullable=True)

    caregiver_profile: Mapped[CaregiverProfile] = relationship(
        "CaregiverProfile", back_populates="relationships", lazy="noload",
    )
    dependent: Mapped[Patient] = relationship("Patient", lazy="noload")


class CaregiverAuditLog(Base):
    """Append-only audit row.

    DPDP §8(6) requires us to be able to prove what a caregiver did
    against a dependent's record. Every mutating endpoint (and the
    "context_switch" + "record.viewed" events) writes a row here via
    :func:`app.services.caregiver_service.write_audit`.
    """

    __tablename__ = "caregiver_audit_log"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    caregiver_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    dependent_patient_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("patients.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    action:        Mapped[str]            = mapped_column(String(100), nullable=False, index=True)
    action_detail: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    ip_address:    Mapped[Optional[str]]  = mapped_column(String(45),  nullable=True)
    user_agent:    Mapped[Optional[str]]  = mapped_column(String(500), nullable=True)
    session_id:    Mapped[Optional[str]]  = mapped_column(String(100), nullable=True)
    timestamp:     Mapped[datetime]       = mapped_column(DateTime(timezone=True), nullable=False)


class DependentLinkedDevice(Base, TimestampMixin):
    """Mobile number registered against a dependent's patient row.

    The dependent's *primary* phone is also stored on
    ``users.mobile`` when the dependent has a portal account (rare for
    minors, common for elderly adults). This table is the canonical
    list when a dependent has multiple phones (e.g. their own + the
    caregiver's number as a backup OTP target).
    """

    __tablename__ = "dependent_linked_devices"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    dependent_patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    device_type:        Mapped[str]              = mapped_column(String(30), nullable=False)
    phone_number:       Mapped[str]              = mapped_column(String(15), nullable=False)
    phone_verified:     Mapped[bool]             = mapped_column(Boolean, default=False, nullable=False)
    phone_verified_at:  Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active:          Mapped[bool]             = mapped_column(Boolean, default=True, nullable=False)
    added_by_user_id:   Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    label:              Mapped[Optional[str]]    = mapped_column(String(100), nullable=True)


# Default permission preset per relationship type — applied at relationship
# creation time. Mirrors §5.2 of the spec exactly. Kept here (not in the
# service) so admin tools and tests can both reference one source of truth.
DEFAULT_PERMISSIONS: dict[CaregiverRelationshipType, dict[str, bool]] = {
    CaregiverRelationshipType.parent_of_minor: {
        "can_view_records": True, "can_book_appointments": True,
        "can_manage_medications": True, "can_manage_devices": True,
        "can_update_profile": True, "can_link_abha": True,
        "can_download_reports": True,
        "can_view_billing": False, "can_share_records": False,
    },
    CaregiverRelationshipType.guardian_of_minor: {
        "can_view_records": True, "can_book_appointments": True,
        "can_manage_medications": True, "can_manage_devices": True,
        "can_update_profile": True, "can_link_abha": True,
        "can_download_reports": True,
        "can_view_billing": True,  "can_share_records": True,
    },
    CaregiverRelationshipType.adult_child_of_elder: {
        "can_view_records": True, "can_book_appointments": True,
        "can_manage_medications": True, "can_manage_devices": True,
        "can_update_profile": True, "can_link_abha": True,
        "can_download_reports": True,
        "can_view_billing": True,  "can_share_records": False,
    },
    CaregiverRelationshipType.legal_guardian: {
        "can_view_records": True, "can_book_appointments": True,
        "can_manage_medications": True, "can_manage_devices": True,
        "can_update_profile": True, "can_link_abha": True,
        "can_download_reports": True,
        "can_view_billing": True,  "can_share_records": True,
    },
    CaregiverRelationshipType.spouse_caregiver: {
        "can_view_records": True, "can_book_appointments": True,
        "can_manage_medications": True, "can_manage_devices": True,
        "can_update_profile": True, "can_link_abha": True,
        "can_download_reports": True,
        "can_view_billing": True,  "can_share_records": False,
    },
}


# Caregiver-agreement version pinned per CaregiverProfile.agreement_version.
# Bump whenever the legal copy materially changes.
CAREGIVER_AGREEMENT_VERSION = "2026-05-v1"
