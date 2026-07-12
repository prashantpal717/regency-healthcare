"""Pydantic schemas for the patient authentication flow.

Two-step login (mobile + password → OTP) plus self-service registration.

Request / response models used by ``routers/auth.py``:

- ``OTPSendRequest`` / ``OTPSendResponse`` — initiate OTP.
- ``OTPVerifyRequest`` / ``TokenResponse`` — verify OTP, get JWT pair.
- ``RefreshRequest`` — exchange a refresh token.
- ``LogoutRequest`` — invalidate a refresh token.
- ``PatientLoginRequest`` / ``PatientLoginResponse`` — step 1: verify mobile +
  password, dispatch OTP to that mobile, return ``next_step="otp"``.
- ``PatientRegisterRequest`` / ``TokenResponse`` — create a brand-new account
  with full clinical profile in a single call.
- ``TokenPayload`` — internal representation of the JWT claims
  (not exposed to clients).
"""

from __future__ import annotations

from datetime import date
from typing import Any, List, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.patient import EmergencyContact
from app.utils.validators import (
    MIN_PASSWORD_LENGTH,
    calc_age,
    normalize_indian_mobile,
    reject_future_or_unrealistic_dob,
    validate_human_name,
    validate_password_strength,
)

MIN_SELF_REGISTRATION_AGE = 18


class OTPSendRequest(BaseModel):
    mobile: str = Field(..., min_length=10, max_length=15)

    @field_validator("mobile")
    @classmethod
    def _validate_mobile(cls, v: str) -> str:
        return normalize_indian_mobile(v)


class OTPSendResponse(BaseModel):
    message: str
    expires_in: int


class OTPVerifyRequest(BaseModel):
    mobile: str
    otp: str = Field(..., min_length=4, max_length=6)

    @field_validator("mobile")
    @classmethod
    def _validate_mobile(cls, v: str) -> str:
        return normalize_indian_mobile(v)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    patient_id: UUID | None = None
    role: str


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str


class TokenPayload(BaseModel):
    sub: str  # user_id
    role: str
    exp: int


# ── Two-step patient login (password + OTP) ─────────────────────────────────


class PatientLoginRequest(BaseModel):
    """Step 1 of the patient login flow: verify mobile + password."""

    mobile: str = Field(..., min_length=10, max_length=15)
    password: str = Field(..., min_length=4, max_length=128)

    @field_validator("mobile")
    @classmethod
    def _validate_mobile(cls, v: str) -> str:
        return normalize_indian_mobile(v)


class PatientLoginResponse(BaseModel):
    """Step 1 succeeded — dispatch an OTP and wait for step 2."""

    next_step: str = "otp"
    message: str = "OTP sent to your mobile"
    expires_in: int = 300


# ── Staff login (doctors, admin, pharmacist, nurse) ─────────────────────────


class StaffLoginRequest(BaseModel):
    """Single-step staff sign-in: email-style username + password.

    Staff don't go through the OTP loop — they sit at clinic terminals where
    mobile delivery isn't always practical. The email pattern is
    ``firstname.lastname[.middlename...]@regencyhealth.co.in``.
    """

    username: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=4, max_length=128)


class StaffLoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: str  # doctor | admin | pharmacist | nurse
    display_name: str
    username: str
    doctor_id: str | None = None


# ── Patient: change password from within the portal ─────────────────────────


class ChangePasswordRequest(BaseModel):
    """Patient changes their own password after authenticating with the old one.

    Both old and new are required so a compromised access token can't
    silently rotate the password — the attacker would still need to know
    the current password.
    """

    old_password: str = Field(..., min_length=4, max_length=128)
    new_password: str = Field(..., min_length=MIN_PASSWORD_LENGTH, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _validate_new_password(cls, v: str) -> str:
        return validate_password_strength(v)


class ChangePasswordResponse(BaseModel):
    message: str = "Password updated"


# ── Patient self-registration ───────────────────────────────────────────────


class PatientRegisterRequest(BaseModel):
    """Single-shot account creation from the portal sign-up page.

    Mirrors the seed-data shape so the resulting Patient row carries all the
    clinical context the dashboard relies on (conditions, allergies, blood
    group, DOB). The OTP step still runs on first login afterwards.

    ``date_of_birth`` is REQUIRED (not just collected) because self-service
    registration is gated at >= 18 (QA audit 2026-07 — "minor account
    creation" finding). A minor's care must go through the caregiver
    "add dependent" flow (``AddDependentRequest`` in ``schemas/caregiver.py``),
    which has its own age/consent checks and doesn't grant the minor their
    own login.
    """

    mobile: str = Field(..., min_length=10, max_length=15)
    password: str = Field(..., min_length=MIN_PASSWORD_LENGTH, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=120)
    date_of_birth: date
    gender: Optional[str] = Field(default=None, description="male | female | other")
    blood_group: Optional[str] = Field(default=None, max_length=5)
    email: Optional[EmailStr] = None
    conditions: List[str] = Field(default_factory=list)
    allergies: List[str] = Field(default_factory=list)
    emergency_contact: Optional[EmergencyContact] = None

    # ── Indian postal address (May 2026) ──────────────────────────────
    # All address fields optional at the schema layer; the registration
    # form on the frontend marks city + pincode as required. Discrete
    # columns (not a single string) so we can later query by
    # city/pincode for facility routing.
    address_line1: Optional[str] = Field(default=None, max_length=200)
    address_line2: Optional[str] = Field(default=None, max_length=200)
    landmark:      Optional[str] = Field(default=None, max_length=200)
    city:          Optional[str] = Field(default=None, max_length=100)
    district:      Optional[str] = Field(default=None, max_length=100)
    state:         Optional[str] = Field(default=None, max_length=100)
    country:       Optional[str] = Field(default="India", max_length=100)
    pincode:       Optional[str] = Field(default=None, min_length=6, max_length=6)

    # ── DPDP Act 2023 consents (May 2026) ─────────────────────────────
    # `consent_data_processing` is REQUIRED — the registration endpoint
    # raises 400 if it's False. The other two are optional and default
    # to False; patients can flip them on later from the profile screen.
    consent_data_processing: bool = Field(
        default=False,
        description="REQUIRED per DPDP §6 — patient consents to processing of personal & health data for medical care",
    )
    consent_marketing: bool = Field(
        default=False,
        description="Optional — wellness programmes and treatment-related outreach via SMS/email/WhatsApp",
    )
    consent_abdm_sharing: bool = Field(
        default=False,
        description="Optional — share health records over ABDM rails when ABHA ID is linked",
    )

    @field_validator("mobile")
    @classmethod
    def _strip_mobile(cls, v: str) -> str:
        return normalize_indian_mobile(v)

    @field_validator("password")
    @classmethod
    def _validate_password(cls, v: str) -> str:
        return validate_password_strength(v)

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, v: str) -> str:
        return validate_human_name(v)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_dob(cls, v: date) -> date:
        v = reject_future_or_unrealistic_dob(v)
        age = calc_age(v)
        if age < MIN_SELF_REGISTRATION_AGE:
            raise ValueError(
                f"You must be {MIN_SELF_REGISTRATION_AGE} or older to create your own "
                "account. To manage care for someone younger, please register your "
                "own account first and add them as a dependent."
            )
        return v

    @field_validator("pincode")
    @classmethod
    def _validate_pincode(cls, v: Optional[str]) -> Optional[str]:
        """Indian PINs are exactly 6 digits — strip whitespace, allow None."""
        if v is None or v == "":
            return None
        digits = "".join(ch for ch in v if ch.isdigit())
        if len(digits) != 6:
            raise ValueError("Pincode must be exactly 6 digits")
        return digits


# ── Forgot / reset password ─────────────────────────────────────────────────
#
# Mirrors the existing OTP-login mechanics (same Redis-backed 4-digit OTP,
# same dev-mode "always 1234" behaviour) but keyed under a distinct
# namespace so a pending login OTP and a pending reset OTP never collide,
# and exchanges the OTP for a short-lived, single-use reset token rather
# than a session — a password reset must never itself mint a JWT.


class ForgotPasswordRequest(BaseModel):
    mobile: str = Field(..., min_length=10, max_length=15)

    @field_validator("mobile")
    @classmethod
    def _validate_mobile(cls, v: str) -> str:
        return normalize_indian_mobile(v)


class ForgotPasswordRequestResponse(BaseModel):
    """Deliberately identical whether or not the mobile is registered — see
    ``auth_service.request_password_reset`` — so this endpoint can't be used
    to enumerate accounts."""

    message: str = "If this mobile is registered, an OTP has been sent."
    expires_in: int = 300


class ForgotPasswordVerifyRequest(BaseModel):
    mobile: str = Field(..., min_length=10, max_length=15)
    otp: str = Field(..., min_length=4, max_length=6)

    @field_validator("mobile")
    @classmethod
    def _validate_mobile(cls, v: str) -> str:
        return normalize_indian_mobile(v)


class ForgotPasswordVerifyResponse(BaseModel):
    reset_token: str
    expires_in: int = 600


class ResetPasswordRequest(BaseModel):
    reset_token: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=MIN_PASSWORD_LENGTH, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _validate_new_password(cls, v: str) -> str:
        return validate_password_strength(v)


class ResetPasswordResponse(BaseModel):
    message: str = "Password has been reset. Please log in."
