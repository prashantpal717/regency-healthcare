"""Pydantic schemas for the IPD bed-management & admission API (`/api/ipd/*`).

Request bodies validate input; response models shape the dicts returned by
:mod:`app.services.ipd_service`. Transport concerns only — no business logic
lives here (see ``routers/CLAUDE.md`` #1).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class WardItem(BaseModel):
    id: UUID
    hospital_id: UUID
    code: str
    name_en: str
    name_hi: str | None = None
    ward_type: str
    floor: str | None = None
    is_active: bool
    total_beds: int = 0
    occupied_beds: int = 0
    vacant_beds: int = 0


class BedItem(BaseModel):
    id: UUID
    ward_id: UUID
    ward_code: str | None = None
    ward_name: str | None = None
    bed_number: str
    status: str
    is_active: bool


class BedBoardWard(BaseModel):
    """A ward plus its beds — the shape the ward/bed board renders."""

    ward: WardItem
    beds: list[BedItem] = []


class AdmissionItem(BaseModel):
    id: UUID
    patient_id: UUID
    patient_name: str
    patient_age: int | None = None
    patient_gender: str | None = None
    attending_doctor_id: UUID | None = None
    doctor_name: str | None = None
    ward_id: UUID | None = None
    ward_name: str | None = None
    bed_id: UUID | None = None
    bed_number: str | None = None
    status: str
    admission_diagnosis: str | None = None
    admitted_at: datetime
    discharged_at: datetime | None = None
    encounter_id: UUID | None = None
    billing_account_id: UUID | None = None


class CreateAdmissionRequest(BaseModel):
    """Admit a patient into a bed.

    ``bed_id`` is optional so a patient can be admitted to the ward queue
    before a bed is assigned; assigning later flips the bed to ``occupied``.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    patient_id: UUID
    bed_id: UUID | None = None
    attending_doctor_id: UUID | None = None
    hospital_id: UUID | None = None
    admission_diagnosis: str | None = Field(default=None, max_length=500)
    encounter_id: UUID | None = None
    billing_account_id: UUID | None = None


class TransferRequest(BaseModel):
    """Move an admitted patient to a different bed."""

    bed_id: UUID


class DischargeAdmissionRequest(BaseModel):
    """Discharge an admitted patient.

    ``free_bed_to`` controls the post-discharge bed state: ``cleaning``
    (default, turnover) or ``vacant`` (immediately re-bookable).
    """

    free_bed_to: str = "cleaning"
