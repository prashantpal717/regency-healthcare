"""Pydantic schemas for the patient portal (profile, dashboard, vitals).

Recent additions (2026-05):
  * Structured Indian postal address on PatientProfile + Update +
    PatientRegisterRequest (House/Town/Landmark/City/State/Country/Pincode).
  * DPDP Act 2023 consent flags: data_processing (required for sign-up),
    marketing (optional), abdm_sharing (optional).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.appointment import AppointmentSummary
from app.schemas.medication import MedicationSummary
from app.utils.validators import (
    normalize_indian_mobile,
    reject_future_or_unrealistic_dob,
    validate_human_name,
)


# Pinned identifier for the consent policy text shown to the patient on
# the registration screen. Bumped whenever the wording materially changes
# so we can render the historical version when a patient invokes their
# DPDP §11 "show me what I agreed to" right.
DPDP_POLICY_VERSION = "2026-05-v1"


class EmergencyContact(BaseModel):
    """Structured emergency contact — replaces the old untyped free-form dict.

    Every field stays optional (the wizard lets a patient fill in just a
    name, or skip the section entirely) but whichever fields ARE supplied
    now get validated — the old shape accepted any junk in any field.

    Write-side only (registration + profile/dependent updates). Still
    persisted as JSON on ``patients.emergency_contact`` — no migration
    needed. Read responses (``PatientProfile``) intentionally stay loosely
    typed (``dict``) so legacy rows saved before this validation existed
    don't fail to deserialize.
    """

    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    relation: Optional[str] = Field(default=None, min_length=2, max_length=40)
    phone: Optional[str] = Field(default=None, min_length=10, max_length=15)
    date_of_birth: Optional[date] = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        return validate_human_name(v)

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        return normalize_indian_mobile(v)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_dob(cls, v: Optional[date]) -> Optional[date]:
        if v is None:
            return v
        return reject_future_or_unrealistic_dob(v)


class PatientAddress(BaseModel):
    """Structured Indian postal address.

    Discrete fields (not a single string) so we can:
      * route patients to their nearest facility by city/pincode,
      * validate PIN code shape independently,
      * render the address in a clean multi-line block on prescriptions.
    """
    address_line1: str | None = Field(None, max_length=200, description="House No / Flat / Building")
    address_line2: str | None = Field(None, max_length=200, description="Town / Village / Area")
    landmark:      str | None = Field(None, max_length=200, description="Nearest landmark — optional, helps last-mile delivery")
    city:          str | None = Field(None, max_length=100)
    district:      str | None = Field(None, max_length=100, description="District — picked from a cascading dropdown when state is supported")
    state:         str | None = Field(None, max_length=100)
    country:       str | None = Field("India", max_length=100)
    pincode:       str | None = Field(None, min_length=4, max_length=10, description="Postal code (6 digits in India)")


class PatientConsents(BaseModel):
    """Snapshot of the patient's current consent state for the profile screen."""
    data_processing:    bool = False
    data_processing_at: datetime | None = None
    marketing:          bool = False
    marketing_at:       datetime | None = None
    abdm_sharing:       bool = False
    abdm_sharing_at:    datetime | None = None
    policy_version:     str | None = None


class VitalRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    recorded_at: datetime
    bp_systolic: int | None = None
    bp_diastolic: int | None = None
    blood_sugar: int | None = None
    heart_rate: int | None = None
    spo2: int | None = None
    weight_kg: Decimal | None = None
    recorded_by: str | None = None


class RiskScore(BaseModel):
    label: str
    value: int
    max_value: int = 100
    level: str  # "low" | "moderate" | "high"


class PatientProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    # Nullable since the caregiver subsystem — dependents (minors, elders
    # without their own phone, etc.) are Patient rows that do not own a
    # User account. Self-Patients always have this set.
    user_id: UUID | None = None
    full_name: str
    date_of_birth: date | None = None
    gender: str | None = None
    blood_group: str | None = None
    abha_id: str | None = None
    conditions: list[Any] = []
    allergies: list[Any] = []
    emergency_contact: dict[str, Any] | None = None
    ai_health_score: int | None = None
    ai_score_delta: int | None = None
    ai_score_updated_at: datetime | None = None
    # Latest AI-generated 80-110 word health summary. Surfaced on the
    # dashboard's Health Insights card on first paint so the patient
    # doesn't see a placeholder while they wait for "Refresh insights".
    ai_summary: str | None = None

    # ── Address (May 2026) ────────────────────────────────────────────
    address_line1: str | None = None
    address_line2: str | None = None
    landmark:      str | None = None
    city:          str | None = None
    district:      str | None = None
    state:         str | None = None
    country:       str | None = None
    pincode:       str | None = None

    # ── DPDP consents (May 2026) ──────────────────────────────────────
    consent_data_processing:    bool = False
    consent_data_processing_at: datetime | None = None
    consent_marketing:          bool = False
    consent_marketing_at:       datetime | None = None
    consent_abdm_sharing:       bool = False
    consent_abdm_sharing_at:    datetime | None = None
    consent_policy_version:     str | None = None


class PatientProfileUpdate(BaseModel):
    """Partial update for the patient profile editor in the portal.

    Every field is optional — the service applies `exclude_none=True` so
    only the fields the client actually sent are written to the DB.
    """

    full_name: str | None = None
    date_of_birth: date | None = None
    gender: str | None = None  # accepted values: male / female / other (case-insensitive)
    blood_group: str | None = None
    conditions: list[str] | None = None
    allergies: list[str] | None = None
    emergency_contact: EmergencyContact | None = None

    # Address fields — all optional, patched in place.
    address_line1: str | None = None
    address_line2: str | None = None
    landmark:      str | None = None
    city:          str | None = None
    district:      str | None = None
    state:         str | None = None
    country:       str | None = None
    pincode:       str | None = None

    # Consent toggles — flipping a flag also stamps the timestamp in
    # the service layer. Patients can turn marketing/ABDM consents on
    # or off later without losing their account; data_processing
    # is required to keep the account active (DPDP §6).
    consent_marketing:    bool | None = None
    consent_abdm_sharing: bool | None = None

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return v
        return validate_human_name(v)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_dob(cls, v: date | None) -> date | None:
        if v is None:
            return v
        return reject_future_or_unrealistic_dob(v)


class PatientDashboard(BaseModel):
    patient: PatientProfile
    latest_vitals: VitalRecord | None = None
    upcoming_appointments: list[AppointmentSummary] = []
    active_medications: list[MedicationSummary] = []
    risk_scores: list[RiskScore] = []


class VitalsHistory(BaseModel):
    latest: VitalRecord | None = None
    history: list[VitalRecord] = []
