"""Pydantic schemas for the patient portal (profile, dashboard, vitals)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.schemas.appointment import AppointmentSummary
from app.schemas.medication import MedicationSummary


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
    user_id: UUID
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
    emergency_contact: dict[str, Any] | None = None


class PatientDashboard(BaseModel):
    patient: PatientProfile
    latest_vitals: VitalRecord | None = None
    upcoming_appointments: list[AppointmentSummary] = []
    active_medications: list[MedicationSummary] = []
    risk_scores: list[RiskScore] = []


class VitalsHistory(BaseModel):
    latest: VitalRecord | None = None
    history: list[VitalRecord] = []
