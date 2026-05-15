"""Pydantic schemas for appointment booking, cancellation, and slot queries."""

from __future__ import annotations

from datetime import date, time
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
    patient_id: UUID
    doctor_id: UUID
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


class AppointmentDetail(AppointmentSummary):
    slot: SlotInfo | None = None
    notes: str | None = None
    patient_id: UUID


class AppointmentSlotsQuery(BaseModel):
    doctor_id: UUID
    date: date
