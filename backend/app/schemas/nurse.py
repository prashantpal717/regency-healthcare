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


class CreateTaskRequest(BaseModel):
    """Create a nursing task against an admission."""

    model_config = ConfigDict(str_strip_whitespace=True)

    admission_id: str
    description: str = Field(min_length=1, max_length=300)
    task_type: str = "other"
    priority: str = "medium"
    due_at: str | None = None  # ISO timestamp
    assigned_to: str | None = None  # user id


class UpdateTaskRequest(BaseModel):
    """Transition a nursing task. ``status`` ∈ pending|in_progress|completed|cancelled."""

    status: str


class TaskItem(BaseModel):
    id: str
    admission_id: str
    patient_name: str
    bed: str
    ward: str
    description: str
    task_type: str
    priority: str
    status: str
    due_at: str | None = None
    completed_at: str | None = None


class HandoverSBAR(BaseModel):
    situation: str | None = None
    background: str | None = None
    assessment: str | None = None
    recommendation: str | None = None


class CreateHandoverRequest(HandoverSBAR):
    """Create (draft) a shift handover note."""

    model_config = ConfigDict(str_strip_whitespace=True)

    shift: str
    ward_id: str | None = None
    hospital_id: str | None = None
    to_nurse_id: str | None = None
    submit: bool = False  # submit immediately instead of saving a draft
    ai_assisted: bool = False


class HandoverItem(HandoverSBAR):
    id: str
    shift: str
    ward_id: str | None = None
    status: str
    ai_assisted: bool = False
    submitted_at: str | None = None
    acknowledged_at: str | None = None
    created_at: str | None = None


class HandoverDraftRequest(BaseModel):
    """Ask the AI helper to draft an SBAR handover for a ward/shift."""

    shift: str = "morning"
    ward_id: str | None = None
    hospital_id: str | None = None


class MARAdministration(BaseModel):
    id: str
    admission_id: str
    patient_id: str
    patient_name: str = ""
    bed: str = ""
    ward: str = ""
    drug_name: str
    dose: str
    route: str | None = None
    scheduled_at: str
    status: str
    overdue: bool = False
    administered_at: str | None = None
    reason: str | None = None
    notes: str | None = None


class AdmissionMAR(BaseModel):
    admission_id: str
    patient_name: str
    bed: str
    ward: str
    date: str
    administrations: list[MARAdministration] = []


class RecordAdministrationRequest(BaseModel):
    """Sign off a scheduled dose. ``action`` ∈ given|held|missed.

    A ``reason`` is required for held/missed (enforced in the service layer).
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    action: str
    route: str | None = None
    reason: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=300)


class CarePlanItemOut(BaseModel):
    id: str
    admission_id: str
    category: str
    description: str
    status: str
    met_at: str | None = None
    created_at: str | None = None


class AddCarePlanItemRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    description: str = Field(min_length=1, max_length=300)
    category: str = "intervention"


class UpdateCarePlanItemRequest(BaseModel):
    status: str  # open | met | cancelled


class IOEventOut(BaseModel):
    id: str
    admission_id: str
    kind: str
    event_type: str
    volume_ml: int
    recorded_at: str
    notes: str | None = None


class IOSummary(BaseModel):
    admission_id: str
    date: str
    intake_ml: int
    output_ml: int
    balance_ml: int
    events: list[IOEventOut] = []


class RecordIORequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    kind: str  # intake | output
    event_type: str = Field(default="other", max_length=40)
    volume_ml: int = Field(gt=0, le=10000)
    notes: str | None = Field(default=None, max_length=200)


class EscalationOut(BaseModel):
    id: str
    admission_id: str
    patient_id: str
    patient_name: str = ""
    bed: str = ""
    ward: str = ""
    severity: str
    reason: str
    vitals_summary: str | None = None
    status: str
    acknowledged_at: str | None = None
    created_at: str | None = None


class RaiseEscalationRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=300)
    severity: str | None = None  # auto-graded from vitals when omitted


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
