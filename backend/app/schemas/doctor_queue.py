"""Doctor OPD queue-orchestrator wire contract (M19.9 Phase 2C).

Backs ``/api/doctor/me/queue/*`` — the live OPD token queue the doctor
works through on ``/doctor/queue/today``. This is the OPD (token) twin of
the legacy demo ``/queue`` board; Teleconsult appointments keep their own
slot-based view.

State machine (per :class:`~app.models.appointment.AppointmentStatus`)::

    waiting ──(call-next)──► in_consultation ──(complete)──► completed
                                              └──(skip)─────► no_show

and the session itself::

    SCHEDULED ──(first call-next)──► ACTIVE ──(manual close / end)──► CLOSED
"""

from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

Gender = Literal["M", "F", "O"]
TokenStatus = Literal["waiting", "in_consultation", "completed", "no_show"]


class QueueTokenEntry(BaseModel):
    """One token in the session — a patient's OPD appointment."""
    appointment_id: str
    token_number: int
    patient_id: str
    patient_name: str
    patient_age: int
    patient_gender: Gender
    chief_complaint: str
    status: TokenStatus
    is_walk_in: bool
    estimated_visit_time: Optional[str] = None   # ISO datetime
    actual_start_time: Optional[str] = None       # ISO datetime (in-consultation)


class QueueTodayResponse(BaseModel):
    """Today's active/next OPD session + its live queue.

    ``session_id`` is ``None`` when the doctor has no OPD session today
    (the UI shows an empty state). When present, ``now_serving`` is the
    token currently in-consultation (or ``None`` when idle), ``waiting``
    is the remaining queue sorted by token number, and the counters drive
    the "X issued / Y cap" badge + capacity stepper.
    """
    doctor_id: str
    doctor_name: str
    date: str                              # ISO "YYYY-MM-DD"
    session_id: Optional[str] = None
    start_time: Optional[str] = None       # "HH:MM"
    end_time: Optional[str] = None         # "HH:MM"
    status: Optional[Literal["SCHEDULED", "ACTIVE", "CLOSED"]] = None
    max_capacity: int = 0
    tokens_issued: int = 0
    tokens_completed: int = 0
    current_serving_token: Optional[int] = None
    # Walk-ins issued beyond the doctor's cap (the conscious-override count).
    walk_ins_beyond_cap: int = 0
    avg_consultation_minutes: float = 0.0
    now_serving: Optional[QueueTokenEntry] = None
    waiting: list[QueueTokenEntry] = Field(default_factory=list)


class WalkInRequest(BaseModel):
    """Front-desk / doctor issues a walk-in token (appended to the queue;
    the only path allowed to exceed ``max_capacity``)."""
    patient_name: str = Field(min_length=1, max_length=120)
    patient_phone: Optional[str] = Field(None, min_length=10, max_length=15)
    chief_complaint: Optional[str] = Field(None, max_length=500)


class CompleteRequest(BaseModel):
    """Complete the in-consultation token. Optional clinical note carried
    onto the appointment (the prescription itself is written via the
    existing prescription flow)."""
    notes: Optional[str] = Field(None, max_length=2000)


class CapacityUpdateRequest(BaseModel):
    """Doctor raises/lowers the live session cap. Lowering below
    ``tokens_issued`` is rejected (409) — issued tokens are never revoked."""
    max_capacity: int = Field(ge=1, le=500)


class WalkInResponse(BaseModel):
    appointment_id: str
    token_number: int
    estimated_visit_time: str
    queue_position: int
    session_date: str
    start_time: str
    doctor_name: str
    avg_consultation_minutes: float
    # M19.9-FIX6 — walk-ins bypass the booking guard (front-desk override),
    # but flag a genuine time clash so the UI can warn ("issued anyway").
    overlap_warning: bool = False
