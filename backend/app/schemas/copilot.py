"""Pydantic schemas for the doctor co-pilot (brief, SOAP, approve/reject)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.schemas.patient import VitalRecord


class CopilotBriefRequest(BaseModel):
    patient_id: UUID
    chief_complaint: str


class DifferentialItem(BaseModel):
    condition: str
    probability: float  # 0.0 – 1.0
    reasoning: str
    investigations: list[str] = []


class PatientBrief(BaseModel):
    patient_id: UUID
    full_name: str
    age: int | None = None
    gender: str | None = None
    conditions: list[str] = []
    allergies: list[str] = []
    current_medications: list[str] = []
    latest_vitals: VitalRecord | None = None
    prior_specialty_visits: int = 0


class CopilotBriefResponse(BaseModel):
    patient_brief: PatientBrief
    differentials: list[DifferentialItem] = []


class SOAPRequest(BaseModel):
    appointment_id: UUID
    consultation_notes: str


class SOAPNoteDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    appointment_id: UUID
    generated_by: str
    subjective: str | None = None
    objective: str | None = None
    assessment: str | None = None
    plan: str | None = None
    status: str
    doctor_notes: str | None = None
    approved_at: datetime | None = None


class SOAPApproveRequest(BaseModel):
    doctor_notes: str | None = None


class SOAPRejectRequest(BaseModel):
    reason: str
