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


class OTPSendRequest(BaseModel):
    mobile: str = Field(..., min_length=10, max_length=15)


class OTPSendResponse(BaseModel):
    message: str
    expires_in: int


class OTPVerifyRequest(BaseModel):
    mobile: str
    otp: str = Field(..., min_length=4, max_length=6)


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
    new_password: str = Field(..., min_length=4, max_length=128)


class ChangePasswordResponse(BaseModel):
    message: str = "Password updated"


# ── Patient self-registration ───────────────────────────────────────────────


class PatientRegisterRequest(BaseModel):
    """Single-shot account creation from the portal sign-up page.

    Mirrors the seed-data shape so the resulting Patient row carries all the
    clinical context the dashboard relies on (conditions, allergies, blood
    group, DOB). The OTP step still runs on first login afterwards.
    """

    mobile: str = Field(..., min_length=10, max_length=15)
    password: str = Field(..., min_length=4, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=120)
    date_of_birth: Optional[date] = None
    gender: Optional[str] = Field(default=None, description="male | female | other")
    blood_group: Optional[str] = Field(default=None, max_length=5)
    email: Optional[EmailStr] = None
    conditions: List[str] = Field(default_factory=list)
    allergies: List[str] = Field(default_factory=list)
    emergency_contact: Optional[dict[str, Any]] = None

    @field_validator("mobile")
    @classmethod
    def _strip_mobile(cls, v: str) -> str:
        digits = "".join(ch for ch in v if ch.isdigit())
        if len(digits) < 10:
            raise ValueError("Mobile must contain at least 10 digits")
        return digits[-10:]
