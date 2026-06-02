"""Pydantic schemas for appointment booking, cancellation, and slot queries."""

from __future__ import annotations

from datetime import date, datetime, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class SlotInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    doctor_id: UUID
    date: date
    start_time: time
    end_time: time
    is_booked: bool


class BookAppointmentRequest(BaseModel):
    # patient_id and doctor_id are derived server-side: the patient comes from
    # the JWT, the doctor comes from the slot. Older clients may still send
    # them — accept and ignore.
    patient_id: UUID | None = None
    doctor_id: UUID | None = None
    slot_id: UUID
    chief_complaint: str | None = None
    type: str = "opd"


class CancelAppointmentRequest(BaseModel):
    reason: str | None = None


class AppointmentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    doctor_id: UUID
    doctor_name: str = ""
    specialty_name_en: str = ""
    hospital_name_en: str = ""
    type: str
    status: str
    appointment_date: date
    appointment_time: time
    chief_complaint: str | None = None
    # M19.9 P2B — OPD token fields. Null for Teleconsult / legacy slot
    # appointments; set for OPD token bookings.
    token_number: int | None = None
    estimated_visit_time: datetime | None = None
    is_walk_in: bool = False
    # M19.10 Front Desk Portal — set when reception checks the patient in.
    checked_in_at: datetime | None = None


class AppointmentDetail(AppointmentSummary):
    slot: SlotInfo | None = None
    notes: str | None = None
    patient_id: UUID


class AppointmentSlotsQuery(BaseModel):
    doctor_id: UUID
    date: date
