"""Pydantic schemas for encounters, consultation notes, and diagnoses."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DiagnosisSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    icd10_code: str | None = None
    description_en: str
    description_hi: str | None = None
    is_primary: bool = False


class ConsultationNoteSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_visible_summary: str | None = None
    chief_complaint: str | None = None


class EncounterListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    encounter_type: str
    status: str
    started_at: datetime
    ended_at: datetime | None = None
    doctor_name: str | None = None
    specialty_name: str | None = None
    hospital_name: str | None = None


class EncounterDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    encounter_type: str
    status: str
    started_at: datetime
    ended_at: datetime | None = None
    doctor_name: str | None = None
    specialty_name: str | None = None
    hospital_name: str | None = None
    consultation_notes: list[ConsultationNoteSummary] = []
    diagnoses: list[DiagnosisSummary] = []
