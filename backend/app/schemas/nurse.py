"""Pydantic schemas for the Nurse portal API (`/api/nurse/*`).

The response shapes mirror the frontend ``NurseDashboardData`` /
``NurseWardPatient`` contract (``frontend/lib/api.ts``) 1:1 so the existing
nurse page renders against the real backend without a type change.

Transport only — aggregation logic lives in :mod:`app.services.nurse_service`.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class LastVitals(BaseModel):
    """Most-recent vitals snapshot rendered on the ward board.

    ``temp`` is degrees **Fahrenheit** (the unit the nurse UI captures and
    displays); the canonical Celsius value is stored on the ``vitals`` row.
    """

    bp: str | None = None  # "systolic/diastolic", e.g. "120/80"
    hr: int | None = None
    spo2: int | None = None
    temp: float | None = None
    recorded_at: str | None = None


class NurseWardPatient(BaseModel):
    id: str  # admission id
    patient_id: str
    patient_name: str
    age: int
    gender: str
    bed: str
    ward: str
    admitted_at: str
    diagnosis: str
    doctor_name: str
    last_vitals: LastVitals | None = None
    vitals_overdue: bool = False


class NurseTask(BaseModel):
    """Nursing task — the real task engine lands in Phase 2; empty for now."""

    id: str
    patient_name: str
    bed: str
    ward: str
    description: str
    priority: str
    status: str
    due_at: str
    completed_at: str | None = None


class NurseDashboard(BaseModel):
    patients_assigned: int
    vitals_overdue: int
    tasks_pending: int
    discharges_ready: int
    ward_patients: list[NurseWardPatient]
    tasks: list[NurseTask]


class VitalReadingItem(BaseModel):
    """One historical vitals reading (newest first) for the detail view."""

    id: str
    recorded_at: str
    bp: str | None = None
    hr: int | None = None
    spo2: int | None = None
    temp: float | None = None
    blood_sugar: int | None = None
    weight_kg: float | None = None
    notes: str | None = None
    recorded_by: str | None = None


class NurseAdmissionDetail(NurseWardPatient):
    vitals_history: list[VitalReadingItem] = []


class RecordVitalsRequest(BaseModel):
    """Record a vitals reading from the bedside.

    Every field is optional so a partial reading (e.g. a quick SpO₂ spot check)
    is valid. ``bp`` is a "systolic/diastolic" string; ``temp`` is °F (converted
    to Celsius for storage). At least one measurement must be present — enforced
    in the service layer (``ValueError`` → HTTP 400).
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    bp: str | None = Field(default=None, max_length=12)
    hr: int | None = Field(default=None, ge=0, le=400)
    spo2: int | None = Field(default=None, ge=0, le=100)
    temp: float | None = Field(default=None, ge=80, le=115)  # °F
    sugar: int | None = Field(default=None, ge=0, le=2000)
    weight: float | None = Field(default=None, ge=0, le=500)  # kg
    notes: str | None = Field(default=None, max_length=500)
