"""OPD token booking wire contract (M19.9 Phase 2B).

Backs ``GET /api/doctors/{id}/sessions`` (what the patient picks from)
and ``POST /api/appointments/opd`` (issue a token). Teleconsult booking
keeps using the existing slot-based ``appointment_service`` path.
"""

from __future__ import annotations

from datetime import date as date_cls
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class OpdSessionOption(BaseModel):
    """One bookable OPD session in the doctor's window."""
    id: str
    session_date: str        # ISO "YYYY-MM-DD"
    weekday: str             # "Mon" / "Tue" …
    start_time: str          # "HH:MM"
    end_time: str            # "HH:MM"
    max_capacity: int
    tokens_issued: int
    tokens_remaining: int
    is_full: bool
    status: Literal["SCHEDULED", "ACTIVE", "CLOSED"]


class TeleconsultDay(BaseModel):
    """Per-day free Teleconsult slot count (the existing slot picker
    handles the actual time selection)."""
    date: str
    weekday: str
    free_slots: int


class DoctorSessionsResponse(BaseModel):
    doctor_id: str
    opd_sessions: list[OpdSessionOption]
    teleconsult_days: list[TeleconsultDay]


class IdentifyRequest(BaseModel):
    """Verify a phone via OTP to start a guest booking (M19.9-FIX6)."""
    phone: str = Field(min_length=10, max_length=15)
    otp: str = Field(min_length=4, max_length=6)


class PatientRosterEntry(BaseModel):
    id: str
    name: str
    age: Optional[int] = None


class IdentifyResponse(BaseModel):
    verified: bool
    patients: list[PatientRosterEntry]


class _GuestIdentity(BaseModel):
    """Identity block shared by guest OPD + Teleconsult bookings.

    The phone must already be verified via ``POST /api/appointments/identify``
    (a Redis flag, not the raw OTP). Then either an existing ``patient_id``
    (must belong to that phone) or a new patient (``new_patient_name`` +
    optional ``new_patient_dob``) which auto-registers a claimable profile.
    Signed-in patients omit all of these — the router uses their JWT.
    """
    phone: Optional[str] = Field(None, min_length=10, max_length=15)
    patient_id: Optional[UUID] = None
    new_patient_name: Optional[str] = Field(None, max_length=120)
    new_patient_dob: Optional[date_cls] = None


class OpdBookingRequest(_GuestIdentity):
    """Book an OPD token (guest or signed-in)."""
    session_id: UUID
    chief_complaint: Optional[str] = Field(None, max_length=500)


class SlotGuestBookingRequest(_GuestIdentity):
    """Book a Teleconsult **slot** (guest or signed-in)."""
    slot_id: UUID
    chief_complaint: Optional[str] = Field(None, max_length=500)


class OpdBookingResponse(BaseModel):
    appointment_id: str
    token_number: int
    estimated_visit_time: str       # ISO datetime
    queue_position: int             # tokens ahead of you + 1
    session_date: str
    start_time: str
    doctor_name: str
    avg_consultation_minutes: float


class TrackerSnapshot(BaseModel):
    """One-shot live-tracker snapshot (M19.9 P2D).

    ``is_opd=False`` for Teleconsult/legacy slot appointments — they carry
    no token queue, so the token/queue fields are null and the UI falls
    back to the normal appointment view.
    """
    appointment_id: str
    is_opd: bool
    status: str
    doctor_name: str
    token_number: Optional[int] = None
    current_serving_token: Optional[int] = None
    position_in_queue: Optional[int] = None
    estimated_visit_time: Optional[str] = None
    eta_minutes_remaining: Optional[int] = None
    session_id: Optional[str] = None
    session_status: Optional[Literal["SCHEDULED", "ACTIVE", "CLOSED"]] = None
    session_date: str
