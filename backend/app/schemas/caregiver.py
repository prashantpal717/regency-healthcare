"""Pydantic schemas for the caregiver subsystem.

Wire shapes for ``/api/caregiver/*`` — kept narrow on purpose so the
dependent payload doesn't leak rows from the underlying ``Patient``
table that aren't relevant to the caregiver UI.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ── Shared ────────────────────────────────────────────────────────────────


RelationshipTypeLiteral = Literal[
    "parent_of_minor",
    "guardian_of_minor",
    "adult_child_of_elder",
    "legal_guardian",
    "spouse_caregiver",
]

RelationshipStatusLiteral = Literal[
    "pending_consent", "active", "suspended", "revoked", "expired", "pending_review",
]


class PermissionFlags(BaseModel):
    """9 boolean permissions per relationship — mirrors §5 of the spec."""
    can_view_records:       bool = True
    can_book_appointments:  bool = True
    can_manage_medications: bool = True
    can_manage_devices:     bool = True
    can_view_billing:       bool = False
    can_download_reports:   bool = True
    can_share_records:      bool = False
    can_update_profile:     bool = True
    can_link_abha:          bool = True


# ── Caregiver profile ─────────────────────────────────────────────────────


class CaregiverProfileResponse(BaseModel):
    """Returned by ``GET /caregiver/profile`` — lets the frontend know
    whether the signed-in user has caregiver mode enabled + the active
    dependent count vs the per-account ceiling."""
    model_config = ConfigDict(from_attributes=True)

    id:                     UUID
    is_caregiver:           bool
    caregiver_verified:     bool
    caregiver_verified_at:  datetime | None = None
    max_dependents_allowed: int
    active_dependent_count: int = 0
    agreement_version:      str | None = None


# ── Dependent record ──────────────────────────────────────────────────────


class DependentSummary(BaseModel):
    """Slim projection used by the dependent-list dropdown.

    NEVER exposes UUIDs that aren't needed by the UI (so the dependent
    user_id stays internal) and NEVER exposes free-form clinical fields
    (conditions / allergies / scores) — the full profile endpoint
    returns those when the caregiver explicitly opens the dependent.
    """
    model_config = ConfigDict(from_attributes=True)

    patient_id:        UUID
    relationship_id:   UUID
    full_name:         str
    age:               int | None = None
    gender:            str | None = None
    is_minor:          bool       = False
    relationship_type: RelationshipTypeLiteral
    status:            RelationshipStatusLiteral
    permissions:       PermissionFlags
    photo_initials:    str | None = None


class DependentDetails(BaseModel):
    """Full dependent profile used by the dependent-detail screen.

    Includes the address + clinical metadata that the caregiver can
    edit (subject to ``can_update_profile``).
    """
    model_config = ConfigDict(from_attributes=True)

    patient_id:        UUID
    relationship_id:   UUID
    full_name:         str
    date_of_birth:     date | None
    age:               int | None
    gender:            str | None
    blood_group:       str | None
    conditions:        list[Any] = []
    allergies:         list[Any] = []
    emergency_contact: dict[str, Any] | None = None
    # Address (reused from Patient row)
    address_line1: str | None = None
    address_line2: str | None = None
    landmark:      str | None = None
    city:          str | None = None
    district:      str | None = None
    state:         str | None = None
    country:       str | None = None
    pincode:       str | None = None
    # Caregiver relationship metadata
    relationship_type: RelationshipTypeLiteral
    status:            RelationshipStatusLiteral
    permissions:       PermissionFlags
    consent_method:    str | None = None
    consent_granted_at: datetime | None = None
    expires_at:        datetime | None = None


# ── Add-dependent payload ────────────────────────────────────────────────


class DependentCoreFields(BaseModel):
    """The minimum data the wizard collects on its first step."""
    first_name:    str  = Field(..., min_length=1, max_length=80)
    last_name:     str  = Field(..., min_length=1, max_length=80)
    date_of_birth: date
    gender:        Literal["male", "female", "other"]
    blood_group:   str | None = None
    dependent_phone: str | None = Field(default=None, description="Dependent's own mobile, optional for minors")

    @field_validator("dependent_phone")
    @classmethod
    def _strip_phone(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        digits = "".join(ch for ch in v if ch.isdigit())
        if len(digits) < 10:
            raise ValueError("dependent_phone must contain at least 10 digits")
        return digits[-10:]


class AddDependentRequest(BaseModel):
    """``POST /caregiver/relationships`` — kick off the add-dependent flow."""
    relationship_type: RelationshipTypeLiteral
    dependent: DependentCoreFields


class AddDependentResponse(BaseModel):
    """Returned after the relationship row is created (status =
    ``pending_consent``). The frontend either prompts for OTP entry
    (if the dependent has a phone) or routes to admin-review.
    """
    relationship_id: UUID
    patient_id:      UUID
    status:          RelationshipStatusLiteral
    consent_token:   str
    requires_otp:    bool
    otp_target_phone: str | None = None  # masked: "98XXXXXX25"


# ── OTP consent ──────────────────────────────────────────────────────────


class ConsentOtpRequest(BaseModel):
    relationship_id: UUID


class ConsentOtpResponse(BaseModel):
    """Returned by ``POST /caregiver/consent/request-otp``.

    ``dev_otp`` is populated ONLY when the server is running in dev mode
    (``APP_ENV=development``) so QA can complete the flow without an
    SMS gateway. Production builds always return ``null``.
    """
    sent:    bool
    expires_in_seconds: int
    masked_phone: str | None = None
    dev_otp:  str | None = None


class ConsentOtpVerifyRequest(BaseModel):
    relationship_id: UUID
    otp:             str = Field(..., min_length=4, max_length=8)


class RelationshipMutationResponse(BaseModel):
    """Generic return when we just want to confirm the new state."""
    relationship_id: UUID
    status:          RelationshipStatusLiteral


# ── Dependent profile update ─────────────────────────────────────────────


class DependentProfileUpdate(BaseModel):
    """Partial update applied to the underlying Patient row."""
    full_name:    str | None = None
    blood_group:  str | None = None
    conditions:   list[str] | None = None
    allergies:    list[str] | None = None
    emergency_contact: dict[str, Any] | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    landmark:      str | None = None
    city:          str | None = None
    district:      str | None = None
    state:         str | None = None
    country:       str | None = None
    pincode:       str | None = None


# ── Linked devices ───────────────────────────────────────────────────────


class LinkedDevice(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:               UUID
    device_type:      Literal["mobile_primary", "mobile_secondary"]
    phone_masked:     str
    phone_verified:   bool
    label:            str | None = None
    is_active:        bool
    added_by_name:    str | None = None


class AddDeviceRequest(BaseModel):
    phone_number: str
    device_type:  Literal["mobile_primary", "mobile_secondary"] = "mobile_primary"
    label:        str | None = None

    @field_validator("phone_number")
    @classmethod
    def _strip(cls, v: str) -> str:
        digits = "".join(ch for ch in v if ch.isdigit())
        if len(digits) < 10:
            raise ValueError("phone_number must contain at least 10 digits")
        return digits[-10:]


class VerifyDeviceRequest(BaseModel):
    otp: str = Field(..., min_length=4, max_length=8)


# ── Active context switcher ──────────────────────────────────────────────


class ContextSwitchRequest(BaseModel):
    context_type: Literal["self", "dependent"]
    dependent_patient_id: UUID | None = None


class ActiveContextResponse(BaseModel):
    context_type: Literal["self", "dependent"]
    dependent_patient_id: UUID | None = None
    dependent_full_name:  str  | None = None
    permissions:          PermissionFlags | None = None
