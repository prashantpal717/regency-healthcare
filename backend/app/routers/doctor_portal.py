"""Doctor's portal — all 5 phases of the clinical MVP.

Self-contained router exposing every doctor-facing endpoint under
``/api/doctor/*``.  In development, the frontend resolves these via MSW;
this router is the real backend implementation.

All data is backed by **in-memory seed stores** (dicts / lists defined
at module level).  This keeps the router functional without Alembic
migrations for the clinical tables.  A future migration will swap these
stores for ORM queries against the real tables.

Endpoint catalogue
------------------

**Phase 1 — Queue**

- ``GET    /queue``                        — today's OPD queue
- ``PATCH  /queue/{id}/status``            — transition appointment status
- ``POST   /queue/emergency``              — insert emergency at queue top

**Phase 2 — Patient canvas + clinical notes**

- ``GET    /patients/{id}``                — full patient canvas
- ``GET    /patients/{id}/vitals``         — vitals list
- ``GET    /patients/{id}/medications``    — medication list
- ``GET    /patients/{id}/history``        — visit history
- ``POST   /notes``                        — create note (draft)
- ``PATCH  /notes/note/{id}/draft``        — update draft content
- ``PATCH  /notes/note/{id}/sign``         — sign (finalise) a note
- ``POST   /notes/note/{id}/amend``        — create amendment
- ``POST   /notes/note/{id}/countersign``  — attending countersignature
- ``GET    /notes/{patient_id}``           — notes for a patient

**Phase 3 — AI features (streaming)**

- ``POST   /ai/patient-brief``    — pre-consultation brief (SSE)
- ``POST   /ai/soap-generate``    — SOAP note from transcript (SSE)
- ``POST   /ai/drug-interaction`` — drug interaction check (JSON)

**Phase 4 — Prescriptions + IPD**

- ``POST   /prescriptions``                    — create prescription
- ``PATCH  /prescriptions/{id}/sign``          — sign prescription
- ``GET    /prescriptions/patient/{pid}``      — list for patient
- ``GET    /prescriptions``                    — list for doctor
- ``GET    /ipd``                              — IPD admission list
- ``GET    /ipd/{id}``                         — admission detail
- ``POST   /ipd/{id}/discharge``               — sign discharge
- ``POST   /ai/discharge-summary``             — discharge summary (SSE)

**Phase 5 — Schedule + Notifications + Templates**

- ``GET    /schedule``                         — 7-day schedule view
- ``PATCH  /schedule/slots/{id}``              — toggle slot status
- ``POST   /schedule/block``                   — block a time range
- ``GET    /notifications``                    — list notifications (last 20)
- ``PATCH  /notifications/{id}/read``          — mark single notification read
- ``POST   /notifications/read-all``           — mark all notifications read
- ``GET    /templates``                        — list clinical templates (?specialty=)
- ``GET    /templates/{id}``                   — single template
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.ai import get_llm_client
from app.ai.prompts import (
    DOCTOR_DRUG_INTERACTION_SYSTEM,
    DOCTOR_PATIENT_BRIEF_SYSTEM,
    DOCTOR_SOAP_GENERATE_SYSTEM,
)

router = APIRouter(prefix="/api/doctor", tags=["doctor-portal"])
log = structlog.get_logger()


# ── Schemas ───────────────────────────────────────────────────────────────────
QueueStatus = Literal["WAITING", "ARRIVED", "IN_CONSULT", "DONE", "NO_SHOW"]
Gender = Literal["M", "F", "O"]


class QueueAppointment(BaseModel):
    id: str
    token: int
    patient_id: str
    patient_name: str
    patient_age: int
    patient_gender: Gender
    chief_complaint: str
    status: QueueStatus
    wait_minutes: int
    scheduled_at: datetime
    is_emergency: bool
    emergency_reason: str | None = None


class DoctorQueue(BaseModel):
    doctor_id: str
    doctor_name: str
    date: str
    appointments: list[QueueAppointment]


class StatusUpdateRequest(BaseModel):
    status: QueueStatus


class StatusUpdateResponse(BaseModel):
    id: str
    status: QueueStatus


class EmergencyInsertRequest(BaseModel):
    patient_name: str = Field(min_length=1)
    chief_complaint: str = Field(min_length=1)
    reason: str = Field(min_length=1, description="Required clinical justification")


# ── In-process seed (replace with DB query in Phase 2+) ──────────────────────
def _today_at(hour: int, minute: int = 0) -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0)


_QUEUE: list[QueueAppointment] = [
    QueueAppointment(
        id="apt-1", token=1, patient_id="p-101", patient_name="Ramesh Kumar",
        patient_age=52, patient_gender="M",
        chief_complaint="Chest pain on exertion, x3 days",
        status="DONE", wait_minutes=0,
        scheduled_at=_today_at(9, 0),
        is_emergency=False, emergency_reason=None,
    ),
    QueueAppointment(
        id="apt-2", token=2, patient_id="p-102", patient_name="Sunita Devi",
        patient_age=47, patient_gender="F",
        chief_complaint="Bilateral knee pain, worse on stairs",
        status="DONE", wait_minutes=0,
        scheduled_at=_today_at(9, 15),
        is_emergency=False, emergency_reason=None,
    ),
    QueueAppointment(
        id="apt-3", token=3, patient_id="p-103", patient_name="Arun Sharma",
        patient_age=34, patient_gender="M",
        chief_complaint="Fever 3 days, body ache, mild cough",
        status="IN_CONSULT", wait_minutes=8,
        scheduled_at=_today_at(9, 30),
        is_emergency=False, emergency_reason=None,
    ),
    QueueAppointment(
        id="apt-4", token=4, patient_id="p-104", patient_name="Meera Patel",
        patient_age=61, patient_gender="F",
        chief_complaint="Follow-up: hypertension, refill needed",
        status="ARRIVED", wait_minutes=12,
        scheduled_at=_today_at(9, 45),
        is_emergency=False, emergency_reason=None,
    ),
    QueueAppointment(
        id="apt-5", token=5, patient_id="p-105", patient_name="Vikram Yadav",
        patient_age=28, patient_gender="M",
        chief_complaint="Palpitations on exertion, occasional dizziness",
        status="ARRIVED", wait_minutes=20,
        scheduled_at=_today_at(10, 0),
        is_emergency=False, emergency_reason=None,
    ),
    QueueAppointment(
        id="apt-6", token=6, patient_id="p-106", patient_name="Lakshmi Iyer",
        patient_age=45, patient_gender="F",
        chief_complaint="Acid reflux, epigastric discomfort post meals",
        status="WAITING", wait_minutes=5,
        scheduled_at=_today_at(10, 15),
        is_emergency=False, emergency_reason=None,
    ),
    QueueAppointment(
        id="apt-7", token=7, patient_id="p-107", patient_name="Rajesh Gupta",
        patient_age=56, patient_gender="M",
        chief_complaint="Diabetes review, sugar logs in",
        status="WAITING", wait_minutes=0,
        scheduled_at=_today_at(10, 30),
        is_emergency=False, emergency_reason=None,
    ),
    QueueAppointment(
        id="apt-8", token=8, patient_id="p-108", patient_name="Pooja Singh",
        patient_age=31, patient_gender="F",
        chief_complaint="Migraine, recurrent, photosensitive",
        status="WAITING", wait_minutes=0,
        scheduled_at=_today_at(10, 45),
        is_emergency=False, emergency_reason=None,
    ),
    QueueAppointment(
        id="apt-9", token=9, patient_id="p-109", patient_name="Anil Mehta",
        patient_age=67, patient_gender="M",
        chief_complaint="Shortness of breath, ankle swelling",
        status="WAITING", wait_minutes=0,
        scheduled_at=_today_at(11, 0),
        is_emergency=False, emergency_reason=None,
    ),
    QueueAppointment(
        id="apt-10", token=10, patient_id="p-110", patient_name="Kavita Reddy",
        patient_age=39, patient_gender="F",
        chief_complaint="Routine cardiac evaluation pre-surgery",
        status="WAITING", wait_minutes=0,
        scheduled_at=_today_at(11, 15),
        is_emergency=False, emergency_reason=None,
    ),
    QueueAppointment(
        id="apt-11", token=11, patient_id="p-111", patient_name="Suresh Nair",
        patient_age=50, patient_gender="M",
        chief_complaint="Lipid panel review + lifestyle counselling",
        status="WAITING", wait_minutes=0,
        scheduled_at=_today_at(11, 30),
        is_emergency=False, emergency_reason=None,
    ),
    QueueAppointment(
        id="apt-12", token=12, patient_id="p-112", patient_name="Neha Bansal",
        patient_age=24, patient_gender="F",
        chief_complaint="Persistent palpitations, anxiety component?",
        status="NO_SHOW", wait_minutes=0,
        scheduled_at=_today_at(8, 45),
        is_emergency=False, emergency_reason=None,
    ),
]

_EMERGENCY_COUNTER = 0


def _sort_queue(items: list[QueueAppointment]) -> list[QueueAppointment]:
    """Emergencies first, then by token number."""
    return sorted(items, key=lambda a: (not a.is_emergency, a.token))


# ── Endpoints ─────────────────────────────────────────────────────────────────
# ── DB-backed queue (Phase 2) ────────────────────────────────────────────────
#
# The QueueBoard component carries 5 live states (WAITING / ARRIVED /
# IN_CONSULT / DONE / NO_SHOW) but the persisted `AppointmentStatus` enum
# only has 4 values (confirmed / completed / cancelled / no_show). Mapping:
#
#   live status      → persisted AppointmentStatus
#   ----------------   --------------------------------
#   WAITING          → confirmed
#   ARRIVED          → confirmed   (transient — UI memory only)
#   IN_CONSULT       → confirmed   (transient — UI memory only)
#   DONE             → completed
#   NO_SHOW          → no_show
#
# ARRIVED/IN_CONSULT therefore reset to WAITING on page refresh. That's
# acceptable for the MVP — the clinically meaningful transitions
# (completed / no_show) are persisted and surface in the patient portal.

from datetime import date as _date
from sqlalchemy import select as _select
from sqlalchemy.ext.asyncio import AsyncSession as _AsyncSession

from uuid import UUID as _UUIDType

from app.database import get_db as _get_db
from app.dependencies import CurrentUser as _CurrentUser, get_current_doctor as _get_current_doctor
# M19.9 Phase 1 — schedule endpoints now hit the real DB via doctor_service
from app.services import doctor_service as _doctor_service
# Nurse-portal Phase 0 — IPD now reads the real admissions table (one source
# of truth shared with the nurse/billing/front-desk portals). The in-memory
# ``_IPD`` seed below is retained only as a fallback when the DB has no
# admissions yet (e.g. fresh test DB), so this rewire is zero-regression.
from app.services import ipd_service as _ipd_service
from app.services import ipd_admission_service as _ipd_admission_service
from app.models.appointment import Appointment as _Appointment, AppointmentStatus as _AppointmentStatus
from app.models.doctor import Doctor as _Doctor
from app.models.patient import Patient as _Patient, Vital as _Vital
from app.models.medication import Medication as _Medication, MedicationStatus as _MedicationStatus


def _try_uuid(value: str) -> _UUIDType | None:
    """Parse a path id as a UUID, or ``None`` for legacy in-memory ids (``adm-1``)."""
    try:
        return _UUIDType(value)
    except (ValueError, AttributeError):
        return None


def _persisted_to_live(s: _AppointmentStatus) -> QueueStatus:
    """Project DB appointment status onto the QueueBoard's live status set."""
    if s == _AppointmentStatus.completed:
        return "DONE"
    if s == _AppointmentStatus.no_show:
        return "NO_SHOW"
    if s == _AppointmentStatus.cancelled:
        return "NO_SHOW"
    return "WAITING"


def _live_to_persisted(s: QueueStatus) -> _AppointmentStatus:
    """Inverse of `_persisted_to_live` — only DONE/NO_SHOW change the DB."""
    if s == "DONE":
        return _AppointmentStatus.completed
    if s == "NO_SHOW":
        return _AppointmentStatus.no_show
    return _AppointmentStatus.confirmed


def _compute_age(dob: _date | None) -> int:
    if dob is None:
        return 0
    today = _date.today()
    years = today.year - dob.year
    if (today.month, today.day) < (dob.month, dob.day):
        years -= 1
    return max(years, 0)


def _gender_letter(gender: object) -> Gender:
    """Project the patient.gender enum to the M / F / O alphabet the UI uses."""
    if gender is None:
        return "O"
    val = getattr(gender, "value", str(gender)).lower()
    if val == "male":
        return "M"
    if val == "female":
        return "F"
    return "O"


@router.get("/queue", response_model=DoctorQueue)
async def get_queue(
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> DoctorQueue:
    """Today's OPD queue for the signed-in doctor.

    Reads ``Appointment`` joined with ``Patient`` for the JWT's ``doctor_id``
    and ``appointment_date == today``. Cancelled appointments are excluded
    so the board shows only relevant entries. Tokens are assigned 1-based
    by appointment time within the day.
    """
    assert user.doctor_id is not None
    today = _date.today()

    doctor = (
        await db.execute(_select(_Doctor).where(_Doctor.id == user.doctor_id))
    ).scalar_one_or_none()
    if doctor is None:
        raise HTTPException(status_code=404, detail="Doctor not found")

    rows = (
        await db.execute(
            _select(_Appointment, _Patient)
            .join(_Patient, _Appointment.patient_id == _Patient.id)
            .where(
                _Appointment.doctor_id == user.doctor_id,
                _Appointment.appointment_date == today,
                _Appointment.status != _AppointmentStatus.cancelled,
            )
            .order_by(_Appointment.appointment_time)
        )
    ).all()

    appointments: list[QueueAppointment] = []
    for idx, r in enumerate(rows, start=1):
        appt = r.Appointment
        patient = r.Patient
        scheduled_at = datetime.combine(
            appt.appointment_date,
            appt.appointment_time,
            tzinfo=timezone.utc,
        )
        appointments.append(
            QueueAppointment(
                id=str(appt.id),
                token=idx,
                patient_id=str(patient.id),
                patient_name=patient.full_name,
                patient_age=_compute_age(patient.date_of_birth),
                patient_gender=_gender_letter(patient.gender),
                chief_complaint=appt.chief_complaint or "—",
                status=_persisted_to_live(appt.status),
                wait_minutes=0,
                scheduled_at=scheduled_at,
                is_emergency=False,
                emergency_reason=None,
            )
        )

    return DoctorQueue(
        doctor_id=str(doctor.id),
        doctor_name=doctor.full_name,
        date=today.isoformat(),
        appointments=_sort_queue(appointments),
    )


@router.patch(
    "/queue/{appointment_id}/status",
    response_model=StatusUpdateResponse,
)
async def update_queue_status(
    appointment_id: str,
    body: StatusUpdateRequest,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> StatusUpdateResponse:
    """Update an appointment's queue status.

    DONE and NO_SHOW are persisted to ``Appointment.status``; WAITING /
    ARRIVED / IN_CONSULT are transient UI states that don't survive a
    refresh (see the mapping table at the top of the file). The doctor can
    only mutate appointments they own.
    """
    from uuid import UUID as _UUID

    try:
        appt_uuid = _UUID(appointment_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid appointment id") from exc

    appt = (
        await db.execute(_select(_Appointment).where(_Appointment.id == appt_uuid))
    ).scalar_one_or_none()
    if appt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Appointment {appointment_id} not found",
        )
    if appt.doctor_id != user.doctor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only update your own appointments",
        )

    new_persisted = _live_to_persisted(body.status)
    if appt.status != new_persisted:
        appt.status = new_persisted
        await db.commit()

        # Feedback ecosystem Phase 1 — best-effort post-visit survey
        # trigger; never raises into the queue flow. The engine's context
        # dedupe makes this idempotent with the OPD complete path.
        if new_persisted == _AppointmentStatus.completed:
            from app.services.feedback_service import fire_appointment_completed

            await fire_appointment_completed(db, appt)

    return StatusUpdateResponse(id=appointment_id, status=body.status)


@router.post(
    "/queue/emergency",
    response_model=QueueAppointment,
    status_code=status.HTTP_201_CREATED,
)
async def insert_emergency(body: EmergencyInsertRequest) -> QueueAppointment:
    """Insert an emergency patient at the top of the queue with a required reason."""
    global _EMERGENCY_COUNTER
    _EMERGENCY_COUNTER += 1
    new_apt = QueueAppointment(
        id=f"apt-emg-{_EMERGENCY_COUNTER}-{uuid.uuid4().hex[:6]}",
        token=0,                              # 0 = emergency, displayed as "EMG"
        patient_id=f"p-emg-{_EMERGENCY_COUNTER}",
        patient_name=body.patient_name,
        patient_age=0,
        patient_gender="O",
        chief_complaint=body.chief_complaint,
        status="ARRIVED",
        wait_minutes=0,
        scheduled_at=datetime.now(timezone.utc),
        is_emergency=True,
        emergency_reason=body.reason,
    )
    _QUEUE.insert(0, new_apt)
    return new_apt


# ── Patient canvas + clinical notes (Phase 2) ────────────────────────────────
NoteType = Literal["SOAP", "PROGRESS", "DISCHARGE"]
NoteStatus = Literal["DRAFT", "PENDING_COUNTERSIGNATURE", "FINALIZED"]


class CanvasMedication(BaseModel):
    id: str
    name: str
    dose: str
    frequency: str
    start_date: str
    with_food: bool


class CanvasVital(BaseModel):
    id: str
    recorded_at: datetime
    bp_systolic: int
    bp_diastolic: int
    heart_rate: int
    spo2: int
    weight_kg: float | None = None
    temp_c: float | None = None
    blood_sugar: int | None = None


class CanvasVisit(BaseModel):
    id: str
    date: datetime
    encounter_type: Literal["OPD", "IPD", "EMERGENCY"]
    doctor: str
    chief_complaint: str
    diagnosis: str
    notes_count: int


class PatientCanvas(BaseModel):
    id: str
    name: str
    age: int
    gender: Gender
    dob: str
    mrn: str
    blood_group: str
    phone: str
    allergies: list[str]
    active_medications: list[CanvasMedication]
    recent_vitals: list[CanvasVital]
    visit_history: list[CanvasVisit]


class ClinicalNote(BaseModel):
    id: str
    patient_id: str
    doctor_id: str
    doctor_name: str
    note_type: NoteType
    status: NoteStatus
    subjective: str
    objective: str
    assessment: str
    plan: str
    ai_generated: bool
    parent_note_id: str | None
    amendment_reason: str | None
    version: int
    countersigned_by: str | None
    countersigned_by_name: str | None
    countersigned_at: datetime | None
    signed_at: datetime | None
    created_at: datetime


class CreateNoteRequest(BaseModel):
    patient_id: str
    note_type: NoteType = "SOAP"
    subjective: str = ""
    objective: str = ""
    assessment: str = ""
    plan: str = ""
    ai_generated: bool = False


class UpdateNoteDraftRequest(BaseModel):
    subjective: str | None = None
    objective: str | None = None
    assessment: str | None = None
    plan: str | None = None


class AmendNoteRequest(BaseModel):
    reason: str = Field(min_length=1)
    subjective: str | None = None
    objective: str | None = None
    assessment: str | None = None
    plan: str | None = None


_DOCTOR_ID = "d-drsharma"
_DOCTOR_NAME = "Dr. Priya Sharma"


def _days_ago(n: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=n)


_CANVAS: dict[str, PatientCanvas] = {
    "p-101": PatientCanvas(
        id="p-101", name="Ramesh Kumar", age=52, gender="M",
        dob="1973-10-14", mrn="RH-2024-00101", blood_group="B+",
        phone="+91 98765 43210", allergies=["Penicillin", "Sulpha drugs"],
        active_medications=[
            CanvasMedication(id="m-1", name="Amlodipine 5mg",   dose="5 mg",   frequency="Once daily",    start_date=_days_ago(120).isoformat(), with_food=False),
            CanvasMedication(id="m-2", name="Metformin 500mg",  dose="500 mg", frequency="Twice daily",   start_date=_days_ago(365).isoformat(), with_food=True),
            CanvasMedication(id="m-3", name="Atorvastatin 10mg",dose="10 mg",  frequency="Once at night", start_date=_days_ago(60).isoformat(),  with_food=False),
        ],
        recent_vitals=[
            CanvasVital(id=f"v-{i}", recorded_at=_days_ago(d), bp_systolic=s, bp_diastolic=ds, heart_rate=hr, spo2=sp, weight_kg=w, temp_c=t, blood_sugar=sg)
            for i, (d, s, ds, hr, sp, w, t, sg) in enumerate([
                (0, 138, 88, 78, 98, 82, 36.8, 142),
                (7, 142, 90, 80, 97, 82, None, 156),
                (30, 146, 92, 82, 97, 83, None, 168),
                (60, 148, 95, 84, 96, 83, None, 174),
                (90, 152, 96, 86, 96, 84, None, 182),
            ], start=1)
        ],
        visit_history=[
            CanvasVisit(id="h-1", date=_days_ago(7),  encounter_type="OPD",       doctor=_DOCTOR_NAME,    chief_complaint="BP review + refills",  diagnosis="Hypertension, controlled",       notes_count=1),
            CanvasVisit(id="h-2", date=_days_ago(30), encounter_type="OPD",       doctor=_DOCTOR_NAME,    chief_complaint="Elevated sugar logs",  diagnosis="Type 2 DM, suboptimal control",  notes_count=1),
            CanvasVisit(id="h-3", date=_days_ago(95), encounter_type="EMERGENCY", doctor="Dr. R. Verma",  chief_complaint="Acute chest pain",     diagnosis="Atypical chest pain, ruled out ACS", notes_count=2),
        ],
    ),
}


def _approximate_dob(age: int) -> str:
    """Synthesize 1-Jan-(currentYear − age) so DOB matches the patient's age."""
    year = datetime.now(timezone.utc).year - age
    return f"{year}-01-01"


def _mrn_for(pid: str) -> str:
    """Build a stable MRN from the patient id (strip ``p-`` prefix)."""
    numeric = pid.removeprefix("p-")
    return f"RH-2024-{numeric:>05s}"


async def _fallback_canvas(pid: str, db: _AsyncSession) -> PatientCanvas:
    """Construct a canvas for any patient_id that isn't explicitly seeded.

    Recovers the patient's real identity by looking them up in:

      1. Today's OPD queue     — ``_QUEUE``
      2. IPD admissions (real) — ``ipd_service`` (G11: the DB is the source
         of truth for real patients; ``_IPD`` is only a demo-seed fallback
         for ids that were never real DB rows, e.g. ``"p-200"``)
      3. The real ``Patient`` table — any non-admitted OPD/teleconsult
         patient (checked *after* the IPD lookup above, since an admitted
         patient is also a real ``Patient`` row and must still get the
         admission-flavoured canvas, not this one). The live queue's
         "Write prescription" link passes a real ``Patient.id`` UUID;
         before this branch existed, every ordinary (non-IPD) real patient
         fell straight through to the "Unknown Patient" stub at the
         bottom, because nothing here ever queried ``patients`` directly.

    If found, we synthesize the canvas using the real name, age, gender,
    and MRN. Vitals/meds/history start empty — which legitimately matches
    how a fresh OPD patient with no prior records would look.

    Only when none of these sources has the patient (truly unknown id) do
    we return an "Unknown Patient" stub. This makes stale data easy to
    spot during development.
    """
    uuid_pid = _try_uuid(pid)

    # 1) OPD queue lookup
    apt = next((a for a in _QUEUE if a.patient_id == pid), None)
    if apt is not None:
        return PatientCanvas(
            id=pid,
            name=apt.patient_name,
            age=apt.patient_age,
            gender=apt.patient_gender,
            dob=_approximate_dob(apt.patient_age),
            mrn=_mrn_for(pid),
            blood_group="—",
            phone="+91 90000 00000",
            allergies=[],
            active_medications=[],
            recent_vitals=[],
            visit_history=[],
        )

    # 2) IPD admission lookup — real DB admissions first (G11 rewire).
    if uuid_pid is not None:
        db_rows = await _ipd_service.list_admissions(db, status="admitted")
        db_adm = next((r for r in db_rows if r["patient_id"] == uuid_pid), None)
        if db_adm is not None:
            return PatientCanvas(
                id=pid,
                name=db_adm["patient_name"],
                age=db_adm["patient_age"] or 0,
                gender=db_adm["patient_gender"] or "O",
                dob=_approximate_dob(db_adm["patient_age"] or 0),
                mrn=_mrn_for(pid),
                blood_group="—",
                phone="+91 90000 00000",
                allergies=[],
                active_medications=[],
                recent_vitals=[],
                visit_history=[
                    CanvasVisit(
                        id=f"h-{pid}-adm",
                        date=db_adm["admitted_at"],
                        encounter_type="IPD",
                        doctor=db_adm["doctor_name"] or _DOCTOR_NAME,
                        chief_complaint=db_adm["admission_diagnosis"] or "",
                        diagnosis=db_adm["admission_diagnosis"] or "",
                        notes_count=0,
                    )
                ],
            )

    # 3) Real Patient row, not (currently) admitted — e.g. an ordinary
    #    OPD/teleconsult patient reached via the live doctor queue.
    if uuid_pid is not None:
        patient = (
            await db.execute(_select(_Patient).where(_Patient.id == uuid_pid))
        ).scalar_one_or_none()
        if patient is not None:
            today = _date.today()
            age = 0
            if patient.date_of_birth:
                age = today.year - patient.date_of_birth.year - (
                    (today.month, today.day) < (patient.date_of_birth.month, patient.date_of_birth.day)
                )
            gender_map: dict[str, Gender] = {"male": "M", "female": "F", "other": "O"}
            gender: Gender = gender_map.get(
                patient.gender.value if patient.gender else "other", "O"
            )

            vitals_rows = (
                await db.execute(
                    _select(_Vital).where(_Vital.patient_id == patient.id)
                    .order_by(_Vital.recorded_at.desc()).limit(5)
                )
            ).scalars().all()
            recent_vitals = [
                CanvasVital(
                    id=str(v.id), recorded_at=v.recorded_at,
                    bp_systolic=v.bp_systolic or 0, bp_diastolic=v.bp_diastolic or 0,
                    heart_rate=v.heart_rate or 0, spo2=v.spo2 or 0,
                    weight_kg=float(v.weight_kg) if v.weight_kg is not None else None,
                    temp_c=float(v.temperature_c) if v.temperature_c is not None else None,
                    blood_sugar=v.blood_sugar,
                )
                for v in vitals_rows
            ]

            med_rows = (
                await db.execute(
                    _select(_Medication).where(
                        _Medication.patient_id == patient.id,
                        _Medication.status == _MedicationStatus.active,
                    )
                )
            ).scalars().all()
            active_medications = [
                CanvasMedication(
                    id=str(m.id), name=m.name, dose=m.dose, frequency=m.frequency,
                    start_date=m.prescribed_at.isoformat(), with_food=m.with_food,
                )
                for m in med_rows
            ]

            visit_rows = (
                await db.execute(
                    _select(_Appointment, _Doctor)
                    .join(_Doctor, _Appointment.doctor_id == _Doctor.id)
                    .where(
                        _Appointment.patient_id == patient.id,
                        _Appointment.status == _AppointmentStatus.completed,
                    )
                    .order_by(_Appointment.appointment_date.desc()).limit(5)
                )
            ).all()
            visit_history = [
                CanvasVisit(
                    id=str(appt.id),
                    date=datetime.combine(appt.appointment_date, appt.appointment_time, tzinfo=timezone.utc),
                    encounter_type="EMERGENCY" if appt.type.value == "emergency" else "OPD",
                    doctor=doc.full_name,
                    chief_complaint=appt.chief_complaint or "—",
                    diagnosis=appt.notes or appt.chief_complaint or "—",
                    notes_count=1 if appt.notes else 0,
                )
                for appt, doc in visit_rows
            ]

            return PatientCanvas(
                id=pid,
                name=patient.full_name,
                age=age,
                gender=gender,
                dob=patient.date_of_birth.isoformat() if patient.date_of_birth else "1900-01-01",
                mrn=_mrn_for(pid),
                blood_group=patient.blood_group or "—",
                phone="—",
                allergies=list(patient.allergies or []),
                active_medications=active_medications,
                recent_vitals=recent_vitals,
                visit_history=visit_history,
            )

    # 4) Legacy in-memory demo seed — only reached for ids that were never
    #    real DB rows (e.g. "p-200" on a fresh/empty database).
    adm = next((a for a in _IPD if a.patient_id == pid), None)
    if adm is not None:
        return PatientCanvas(
            id=pid,
            name=adm.patient_name,
            age=adm.patient_age,
            gender=adm.patient_gender,
            dob=_approximate_dob(adm.patient_age),
            mrn=_mrn_for(pid),
            blood_group="—",
            phone="+91 90000 00000",
            allergies=[],
            active_medications=[],
            recent_vitals=[],
            visit_history=[
                CanvasVisit(
                    id=f"h-{pid}-adm",
                    date=adm.admitted_at,
                    encounter_type="IPD",
                    doctor=adm.doctor_name,
                    chief_complaint=adm.admission_diagnosis,
                    diagnosis=adm.admission_diagnosis,
                    notes_count=adm.notes_count,
                )
            ],
        )

    # 5) Truly unknown id — make this visible rather than masquerading as
    #    a real patient.
    return PatientCanvas(
        id=pid, name="Unknown Patient", age=0, gender="O",
        dob="1900-01-01", mrn=_mrn_for(pid),
        blood_group="—", phone="—",
        allergies=[], active_medications=[], recent_vitals=[], visit_history=[],
    )


async def _get_canvas(pid: str, db: _AsyncSession) -> PatientCanvas:
    return _CANVAS.get(pid) or await _fallback_canvas(pid, db)


_NOTES: list[ClinicalNote] = [
    ClinicalNote(
        id="note-1", patient_id="p-101",
        doctor_id=_DOCTOR_ID, doctor_name=_DOCTOR_NAME,
        note_type="SOAP", status="FINALIZED",
        subjective="55-yo M known HTN/DM. Reports occasional morning headache.",
        objective="BP 142/90, HR 80, SpO2 97%. CVS normal.",
        assessment="Hypertension — sub-optimal control. Type 2 DM — sub-optimal.",
        plan="Up-titrate Amlodipine to 10mg OD. HbA1c, lipid panel. Review 4 weeks.",
        ai_generated=False, parent_note_id=None, amendment_reason=None, version=1,
        countersigned_by=None, countersigned_by_name=None, countersigned_at=None,
        signed_at=_days_ago(7), created_at=_days_ago(7),
    ),
    ClinicalNote(
        id="note-3", patient_id="p-101",
        doctor_id="d-resident-1", doctor_name="Dr. K. Reddy (Resident)",
        note_type="SOAP", status="PENDING_COUNTERSIGNATURE",
        subjective="Phone follow-up. BP 130s/80s on new dose at home.",
        objective="Self-reported only.",
        assessment="Improving BP control on Amlodipine 10mg.",
        plan="Continue current regimen. In-person review in 4 weeks.",
        ai_generated=False, parent_note_id=None, amendment_reason=None, version=1,
        countersigned_by=None, countersigned_by_name=None, countersigned_at=None,
        signed_at=_days_ago(2), created_at=_days_ago(2),
    ),
]
_NOTE_COUNTER = len(_NOTES)


def _find_note(nid: str) -> ClinicalNote | None:
    return next((n for n in _NOTES if n.id == nid), None)


def _next_note_id() -> str:
    """Return an unused ``note-N`` id.

    The seed list has gaps (``note-1``, ``note-3``), so a bare
    ``len(_NOTES) + 1`` counter collides with seeded ids — the created
    draft then resolves to the seeded note on every subsequent
    draft-update/sign and 409s.
    """
    global _NOTE_COUNTER
    _NOTE_COUNTER += 1
    while _find_note(f"note-{_NOTE_COUNTER}") is not None:
        _NOTE_COUNTER += 1
    return f"note-{_NOTE_COUNTER}"


@router.get("/patients/{patient_id}", response_model=PatientCanvas)
async def get_patient_canvas(
    patient_id: str, db: _AsyncSession = Depends(_get_db)
) -> PatientCanvas:
    return await _get_canvas(patient_id, db)


@router.get("/patients/{patient_id}/vitals", response_model=list[CanvasVital])
async def get_patient_vitals(
    patient_id: str, db: _AsyncSession = Depends(_get_db)
) -> list[CanvasVital]:
    return (await _get_canvas(patient_id, db)).recent_vitals


@router.get("/patients/{patient_id}/medications", response_model=list[CanvasMedication])
async def get_patient_medications(
    patient_id: str, db: _AsyncSession = Depends(_get_db)
) -> list[CanvasMedication]:
    return (await _get_canvas(patient_id, db)).active_medications


@router.get("/patients/{patient_id}/history", response_model=list[CanvasVisit])
async def get_patient_history(
    patient_id: str, db: _AsyncSession = Depends(_get_db)
) -> list[CanvasVisit]:
    return (await _get_canvas(patient_id, db)).visit_history


@router.get("/notes/{patient_id}", response_model=list[ClinicalNote])
async def list_notes(patient_id: str) -> list[ClinicalNote]:
    return sorted(
        [n for n in _NOTES if n.patient_id == patient_id],
        key=lambda n: n.created_at,
        reverse=True,
    )


@router.get("/notes/note/{note_id}", response_model=ClinicalNote)
async def get_note(note_id: str) -> ClinicalNote:
    n = _find_note(note_id)
    if not n:
        raise HTTPException(status_code=404, detail="Note not found")
    return n


@router.post("/notes", response_model=ClinicalNote, status_code=201)
async def create_note(body: CreateNoteRequest) -> ClinicalNote:
    note = ClinicalNote(
        id=_next_note_id(),
        patient_id=body.patient_id,
        doctor_id=_DOCTOR_ID, doctor_name=_DOCTOR_NAME,
        note_type=body.note_type, status="DRAFT",
        subjective=body.subjective, objective=body.objective,
        assessment=body.assessment, plan=body.plan,
        ai_generated=body.ai_generated,
        parent_note_id=None, amendment_reason=None, version=1,
        countersigned_by=None, countersigned_by_name=None, countersigned_at=None,
        signed_at=None, created_at=datetime.now(timezone.utc),
    )
    _NOTES.append(note)
    return note


@router.patch("/notes/note/{note_id}/draft", response_model=ClinicalNote)
async def update_draft(note_id: str, body: UpdateNoteDraftRequest) -> ClinicalNote:
    n = _find_note(note_id)
    if not n:
        raise HTTPException(status_code=404, detail="Note not found")
    if n.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Only DRAFT notes can be edited.")
    if body.subjective is not None: n.subjective = body.subjective
    if body.objective  is not None: n.objective  = body.objective
    if body.assessment is not None: n.assessment = body.assessment
    if body.plan       is not None: n.plan       = body.plan
    return n


@router.patch("/notes/note/{note_id}/sign", response_model=ClinicalNote)
async def sign_note(note_id: str) -> ClinicalNote:
    n = _find_note(note_id)
    if not n:
        raise HTTPException(status_code=404, detail="Note not found")
    if n.status != "DRAFT":
        raise HTTPException(status_code=409, detail=f"Cannot sign note with status {n.status}")
    n.status = "FINALIZED"
    n.signed_at = datetime.now(timezone.utc)
    return n


@router.post("/notes/note/{note_id}/amend", response_model=ClinicalNote, status_code=201)
async def amend_note(note_id: str, body: AmendNoteRequest) -> ClinicalNote:
    original = _find_note(note_id)
    if not original:
        raise HTTPException(status_code=404, detail="Note not found")
    if original.status != "FINALIZED":
        raise HTTPException(status_code=409, detail="Only FINALIZED notes can be amended.")
    amended = ClinicalNote(
        id=_next_note_id(),
        patient_id=original.patient_id,
        doctor_id=_DOCTOR_ID, doctor_name=_DOCTOR_NAME,
        note_type=original.note_type, status="FINALIZED",
        subjective=body.subjective if body.subjective is not None else original.subjective,
        objective=body.objective if body.objective is not None else original.objective,
        assessment=body.assessment if body.assessment is not None else original.assessment,
        plan=body.plan if body.plan is not None else original.plan,
        ai_generated=original.ai_generated,
        parent_note_id=original.id,
        amendment_reason=body.reason.strip(),
        version=original.version + 1,
        countersigned_by=None, countersigned_by_name=None, countersigned_at=None,
        signed_at=datetime.now(timezone.utc),
        created_at=datetime.now(timezone.utc),
    )
    _NOTES.append(amended)
    return amended


@router.post("/notes/note/{note_id}/countersign", response_model=ClinicalNote)
async def countersign_note(note_id: str) -> ClinicalNote:
    n = _find_note(note_id)
    if not n:
        raise HTTPException(status_code=404, detail="Note not found")
    if n.status != "PENDING_COUNTERSIGNATURE":
        raise HTTPException(status_code=409, detail="Note is not pending countersignature.")
    n.status = "FINALIZED"
    n.countersigned_by = _DOCTOR_ID
    n.countersigned_by_name = _DOCTOR_NAME
    n.countersigned_at = datetime.now(timezone.utc)
    return n


# ── AI features (Phase 3) ────────────────────────────────────────────────────
DrugSeverity = Literal["MAJOR", "MODERATE", "MINOR"]
OverallRisk = Literal["HIGH", "MEDIUM", "LOW", "NONE"]


class PatientBriefRequest(BaseModel):
    patient_id: str
    chief_complaint: str | None = None


class SOAPGenerateRequest(BaseModel):
    patient_id: str
    transcript: str = Field(min_length=1)
    specialty: str | None = None


class DrugInteractionItem(BaseModel):
    drugs: list[str]
    severity: DrugSeverity
    description: str


class AllergyConflictItem(BaseModel):
    drug: str
    allergy: str
    severity: DrugSeverity


class DrugInteractionRequest(BaseModel):
    patient_id: str
    new_drugs: list[str] = Field(min_length=1)
    current_medications: list[str] | None = None
    allergies: list[str] | None = None


class DrugInteractionResult(BaseModel):
    interactions: list[DrugInteractionItem]
    allergy_conflicts: list[AllergyConflictItem]
    overall_risk: OverallRisk
    recommendation: str


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, default=str)}\n\n"


def _build_brief_prompt(canvas: PatientCanvas, chief_complaint: str | None) -> str:
    meds = "\n".join(
        f"- {m.name} {m.dose} {m.frequency}" for m in canvas.active_medications
    ) or "- None"
    allergies = ", ".join(canvas.allergies) or "None known"
    last_visit = canvas.visit_history[0] if canvas.visit_history else None
    last_visit_str = (
        f"{last_visit.encounter_type} on {last_visit.date.date().isoformat()} — {last_visit.diagnosis}"
        if last_visit else "No prior encounters on record."
    )
    parts = [
        f"Patient: {canvas.name}, {canvas.age}y {canvas.gender}, MRN {canvas.mrn}",
        f"Allergies: {allergies}",
        "Active medications:\n" + meds,
        f"Most recent encounter: {last_visit_str}",
    ]
    if chief_complaint:
        parts.append(f"Today's chief complaint: {chief_complaint}")
    return "\n\n".join(parts)


def _brief_facts(canvas: PatientCanvas, chief_complaint: str | None) -> dict:
    """Structured patient facts for the DemoClient's grounded offline brief.

    Mirrors ``_build_brief_prompt`` so demo mode summarises the same
    documented data the live prompt sees (never generic canned text).
    """
    latest = canvas.recent_vitals[0] if canvas.recent_vitals else None
    last_visit = canvas.visit_history[0] if canvas.visit_history else None
    vital_parts: list[str] = []
    if latest:
        # The canvas schema coerces unrecorded vitals to 0 — skip those so
        # the brief never states a fake reading (e.g. "SpO2 0%").
        if latest.bp_systolic and latest.bp_diastolic:
            vital_parts.append(f"BP {latest.bp_systolic}/{latest.bp_diastolic} mmHg")
        if latest.heart_rate:
            vital_parts.append(f"HR {latest.heart_rate} bpm")
        if latest.spo2:
            vital_parts.append(f"SpO2 {latest.spo2}%")
        if latest.blood_sugar:
            vital_parts.append(f"blood sugar {latest.blood_sugar} mg/dL")
    return {
        "name": canvas.name,
        "age": canvas.age,
        "gender": canvas.gender,
        "mrn": canvas.mrn,
        "blood_group": canvas.blood_group,
        "allergies": list(canvas.allergies),
        "medications": [
            f"{m.name} ({m.frequency})" for m in canvas.active_medications
        ],
        "latest_vitals": (
            ", ".join(vital_parts)
            + f" (recorded {latest.recorded_at.date().isoformat()})"
            if latest and vital_parts else None
        ),
        "last_visit": (
            f"{last_visit.encounter_type} on {last_visit.date.date().isoformat()} "
            f"with {last_visit.doctor} — {last_visit.diagnosis}"
            if last_visit else None
        ),
        "chief_complaint": chief_complaint,
    }


def _build_soap_prompt(canvas: PatientCanvas, transcript: str, specialty: str | None) -> str:
    allergies = ", ".join(canvas.allergies) or "None known"
    parts = [
        f"Patient: {canvas.name}, {canvas.age}y {canvas.gender}",
        f"Allergies: {allergies}",
        f"Consultation transcript / notes:\n{transcript}",
    ]
    if specialty:
        parts.append(f"Specialty context: {specialty}")
    return "\n\n".join(parts)


def _parse_soap(text: str) -> dict[str, str]:
    """Parse model output into S/O/A/P fields.

    Handles two formats:
      1. ``S:\n... O:\n... A:\n... P:\n...`` (new doctor-portal prompt)
      2. ``{"subjective": "...", "objective": "...", ...}`` (DemoClient JSON)
    """
    out = {"subjective": "", "objective": "", "assessment": "", "plan": ""}
    stripped = text.strip()

    # Try JSON first (DemoClient + any model that returned JSON despite prompt)
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
            for k in out:
                if isinstance(data.get(k), str):
                    out[k] = data[k].strip()
            if any(out.values()):
                return out
        except json.JSONDecodeError:
            pass

    # Fall back to S:/O:/A:/P: section parsing
    pattern = re.compile(r"^([SOAP]):\s*$", re.MULTILINE)
    matches = list(pattern.finditer(text))
    sections = ["subjective", "objective", "assessment", "plan"]
    by_letter = dict(zip("SOAP", sections, strict=True))
    for i, m in enumerate(matches):
        key = by_letter.get(m.group(1))
        if not key:
            continue
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        out[key] = text[start:end].strip()
    return out


@router.post("/ai/patient-brief")
async def stream_patient_brief(
    body: PatientBriefRequest, db: _AsyncSession = Depends(_get_db)
) -> StreamingResponse:
    canvas = await _get_canvas(body.patient_id, db)
    user_prompt = _build_brief_prompt(canvas, body.chief_complaint)

    async def gen():
        try:
            client = get_llm_client()
            async for chunk in client.stream(
                system=DOCTOR_PATIENT_BRIEF_SYSTEM,
                messages=[{"role": "user", "content": user_prompt}],
                max_tokens=400,
                intent="patient_brief",
                brief_facts=_brief_facts(canvas, body.chief_complaint),
            ):
                yield _sse({"type": "token", "content": chunk})
            yield _sse({"type": "done"})
        except Exception as exc:  # noqa: BLE001 — surface error to UI
            log.warning("patient_brief_stream_failed", error=str(exc))
            yield _sse({"type": "error", "message": "AI service unavailable"})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/ai/soap-generate")
async def stream_soap(
    body: SOAPGenerateRequest, db: _AsyncSession = Depends(_get_db)
) -> StreamingResponse:
    canvas = await _get_canvas(body.patient_id, db)
    user_prompt = _build_soap_prompt(canvas, body.transcript, body.specialty)

    async def gen():
        accumulated = ""
        try:
            client = get_llm_client()
            async for chunk in client.stream(
                system=DOCTOR_SOAP_GENERATE_SYSTEM,
                messages=[{"role": "user", "content": user_prompt}],
                max_tokens=1500,
                intent="soap",
            ):
                accumulated += chunk
                yield _sse({"type": "token", "content": chunk})
            soap = _parse_soap(accumulated)
            yield _sse({"type": "soap", **soap})
            yield _sse({"type": "done"})
        except Exception as exc:  # noqa: BLE001
            log.warning("soap_stream_failed", error=str(exc))
            yield _sse({"type": "error", "message": "AI service unavailable"})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/ai/drug-interaction", response_model=DrugInteractionResult)
async def check_drug_interactions(
    body: DrugInteractionRequest, db: _AsyncSession = Depends(_get_db)
) -> DrugInteractionResult:
    canvas = await _get_canvas(body.patient_id, db)
    current = body.current_medications or [m.name for m in canvas.active_medications]
    allergies = body.allergies or canvas.allergies

    user_prompt = (
        f"NEW drugs being added:\n- " + "\n- ".join(body.new_drugs) + "\n\n"
        f"Existing medications:\n- " + ("\n- ".join(current) if current else "None") + "\n\n"
        f"Known allergies: {', '.join(allergies) or 'None'}\n"
    )

    try:
        client = get_llm_client()
        raw = await client.complete(
            system=DOCTOR_DRUG_INTERACTION_SYSTEM,
            messages=[{"role": "user", "content": user_prompt}],
            max_tokens=600,
        )
        cleaned = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
        data = json.loads(cleaned)
        return DrugInteractionResult(**data)
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        log.warning("drug_interaction_parse_failed", error=str(exc))
        return DrugInteractionResult(
            interactions=[],
            allergy_conflicts=[],
            overall_risk="NONE",
            recommendation=(
                "Unable to evaluate interactions automatically. "
                "Please verify manually before prescribing."
            ),
        )


# â”€â”€ Phase 4: Prescriptions, IPD, Discharge Summary â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
DrugRoute = Literal["ORAL", "IV", "IM", "SC", "TOPICAL", "INHALATION", "OTHER"]
PrescriptionStatus = Literal["DRAFT", "SIGNED"]
AdmissionStatus = Literal["ADMITTED", "DISCHARGED"]


class PrescriptionDrug(BaseModel):
    name: str = Field(min_length=1)
    dose: str
    frequency: str
    route: DrugRoute = "ORAL"
    duration: str
    instructions: str = ""


class Prescription(BaseModel):
    id: str
    patient_id: str
    patient_name: str
    patient_age: int
    patient_gender: Gender
    doctor_id: str
    doctor_name: str
    doctor_reg_no: str
    drugs: list[PrescriptionDrug]
    interaction_result: DrugInteractionResult | None = None
    icd10_codes: list[str] = []
    diagnosis: str = ""
    status: PrescriptionStatus = "DRAFT"
    signed_at: datetime | None = None
    created_at: datetime


class CreatePrescriptionRequest(BaseModel):
    patient_id: str
    drugs: list[PrescriptionDrug] = Field(min_length=1)
    diagnosis: str = ""
    icd10_codes: list[str] = []
    interaction_result: DrugInteractionResult | None = None


class IPDAdmission(BaseModel):
    id: str
    patient_id: str
    patient_name: str
    patient_age: int
    patient_gender: Gender
    primary_doctor_id: str
    doctor_name: str
    ward: str
    bed_number: str
    admission_diagnosis: str
    status: AdmissionStatus
    admitted_at: datetime
    discharged_at: datetime | None = None
    notes_count: int = 0


class DischargeSummary(BaseModel):
    admission_reason: str
    hospital_course: str
    procedures: str
    medications_on_discharge: str
    follow_up_plan: str


class IPDAdmissionDetail(IPDAdmission):
    progress_notes: list[ClinicalNote] = []
    medications: list[CanvasMedication] = []
    vitals: list[CanvasVital] = []
    discharge_summary: DischargeSummary | None = None


class DischargeRequest(BaseModel):
    summary: DischargeSummary


class DischargeSummaryRequest(BaseModel):
    admission_id: str


class AdviseAdmissionRequest(BaseModel):
    """A doctor advises admission for a patient from the encounter canvas (G3)."""

    patient_id: str
    encounter_id: str | None = None
    urgency: str = "routine"
    preferred_ward_type: str | None = None
    preferred_bed_class: str | None = None
    provisional_diagnosis: str | None = None


class AdviseAdmissionResponse(BaseModel):
    id: str
    status: str


_DOCTOR_REG_NO = "UPMC-12345"

_PRESCRIPTIONS: list[Prescription] = [
    Prescription(
        id="rx-1", patient_id="p-101",
        patient_name="Ramesh Kumar", patient_age=52, patient_gender="M",
        doctor_id=_DOCTOR_ID, doctor_name=_DOCTOR_NAME, doctor_reg_no=_DOCTOR_REG_NO,
        drugs=[
            PrescriptionDrug(name="Amlodipine 10mg", dose="10 mg",
                             frequency="Once daily", route="ORAL",
                             duration="Continue", instructions="Take in the morning"),
            PrescriptionDrug(name="Metformin 500mg", dose="500 mg",
                             frequency="Twice daily", route="ORAL",
                             duration="Continue", instructions="Take with meals"),
        ],
        icd10_codes=["I10", "E11.9"],
        diagnosis="Hypertension; Type 2 Diabetes Mellitus",
        status="SIGNED",
        signed_at=_days_ago(7),
        created_at=_days_ago(7),
    ),
]
_RX_COUNTER = len(_PRESCRIPTIONS)


def _find_rx(rid: str) -> Prescription | None:
    return next((r for r in _PRESCRIPTIONS if r.id == rid), None)


_IPD: list[IPDAdmission] = [
    IPDAdmission(
        id="adm-1", patient_id="p-200",
        patient_name="Hari Prasad", patient_age=64, patient_gender="M",
        primary_doctor_id=_DOCTOR_ID, doctor_name=_DOCTOR_NAME,
        ward="Cardiology", bed_number="C-204",
        admission_diagnosis="Acute coronary syndrome - NSTEMI",
        status="ADMITTED", admitted_at=_days_ago(2), notes_count=2,
    ),
    IPDAdmission(
        id="adm-2", patient_id="p-201",
        patient_name="Geeta Devi", patient_age=58, patient_gender="F",
        primary_doctor_id=_DOCTOR_ID, doctor_name=_DOCTOR_NAME,
        ward="General", bed_number="G-118",
        admission_diagnosis="Community-acquired pneumonia",
        status="ADMITTED", admitted_at=_days_ago(1), notes_count=1,
    ),
    IPDAdmission(
        id="adm-3", patient_id="p-202",
        patient_name="Ravi Tewari", patient_age=71, patient_gender="M",
        primary_doctor_id=_DOCTOR_ID, doctor_name=_DOCTOR_NAME,
        ward="ICU", bed_number="ICU-3",
        admission_diagnosis="Septic shock, post-op",
        status="ADMITTED", admitted_at=_days_ago(4), notes_count=5,
    ),
]


def _find_admission(aid: str) -> IPDAdmission | None:
    return next((a for a in _IPD if a.id == aid), None)


def _build_admission_detail(adm: IPDAdmission) -> IPDAdmissionDetail:
    canvas = _CANVAS.get(adm.patient_id)
    return IPDAdmissionDetail(
        **adm.model_dump(),
        progress_notes=[],
        medications=canvas.active_medications if canvas else [],
        vitals=canvas.recent_vitals if canvas else [],
        discharge_summary=None,
    )


# ── DB read-through mappers (Phase 0) ────────────────────────────────────────
# Project a real ``admissions`` row (as returned by ipd_service) onto the
# doctor-portal IPD contract so the existing frontend renders unchanged.

def _db_status_to_portal(status: str) -> AdmissionStatus:
    return "ADMITTED" if status == "admitted" else "DISCHARGED"


def _db_admission_to_ipd(d: dict) -> IPDAdmission:
    return IPDAdmission(
        id=str(d["id"]),
        patient_id=str(d["patient_id"]),
        patient_name=d["patient_name"],
        patient_age=d["patient_age"] or 0,
        patient_gender=d["patient_gender"] or "O",
        primary_doctor_id=str(d["attending_doctor_id"]) if d["attending_doctor_id"] else _DOCTOR_ID,
        doctor_name=d["doctor_name"] or _DOCTOR_NAME,
        ward=d["ward_name"] or "—",
        bed_number=d["bed_number"] or "—",
        admission_diagnosis=d["admission_diagnosis"] or "",
        status=_db_status_to_portal(d["status"]),
        admitted_at=d["admitted_at"],
        discharged_at=d["discharged_at"],
        notes_count=0,
    )


async def _db_admission_detail(
    db: _AsyncSession, admission_id: _UUIDType
) -> IPDAdmissionDetail | None:
    """Build the IPD detail for a DB admission, or ``None`` if it doesn't exist.

    Medications and vitals are pulled from the real ``medications`` / ``vitals``
    tables for the admitted patient. Progress notes are left empty here (the
    nursing-notes feature lands in a later nurse-portal phase).
    """
    try:
        d = await _ipd_service.get_admission(db, admission_id)
    except LookupError:
        return None

    patient_id = d["patient_id"]
    meds = (
        await db.execute(
            _select(_Medication).where(
                _Medication.patient_id == patient_id,
                _Medication.status == _MedicationStatus.active,
            )
        )
    ).scalars().all()
    vitals = (
        await db.execute(
            _select(_Vital)
            .where(_Vital.patient_id == patient_id)
            .order_by(_Vital.recorded_at.desc())
            .limit(10)
        )
    ).scalars().all()

    return IPDAdmissionDetail(
        **_db_admission_to_ipd(d).model_dump(),
        progress_notes=[],
        medications=[
            CanvasMedication(
                id=str(m.id), name=m.name, dose=m.dose, frequency=m.frequency,
                start_date=m.prescribed_at.isoformat(), with_food=m.with_food,
            )
            for m in meds
        ],
        vitals=[
            CanvasVital(
                id=str(v.id), recorded_at=v.recorded_at,
                bp_systolic=v.bp_systolic or 0, bp_diastolic=v.bp_diastolic or 0,
                heart_rate=v.heart_rate or 0, spo2=v.spo2 or 0,
                weight_kg=float(v.weight_kg) if v.weight_kg is not None else None,
                temp_c=float(v.temperature_c) if v.temperature_c is not None else None,
                blood_sugar=v.blood_sugar,
            )
            for v in vitals
        ],
        discharge_summary=None,
    )


@router.get("/prescriptions", response_model=list[Prescription])
async def list_prescriptions() -> list[Prescription]:
    return sorted(_PRESCRIPTIONS, key=lambda p: p.created_at, reverse=True)


@router.get("/prescriptions/patient/{patient_id}", response_model=list[Prescription])
async def list_prescriptions_for_patient(patient_id: str) -> list[Prescription]:
    return sorted(
        [p for p in _PRESCRIPTIONS if p.patient_id == patient_id],
        key=lambda p: p.created_at,
        reverse=True,
    )


@router.get("/prescriptions/{rx_id}", response_model=Prescription)
async def get_prescription(rx_id: str) -> Prescription:
    rx = _find_rx(rx_id)
    if not rx:
        raise HTTPException(404, "Prescription not found")
    return rx


@router.post("/prescriptions", response_model=Prescription, status_code=201)
async def create_prescription(
    body: CreatePrescriptionRequest, db: _AsyncSession = Depends(_get_db)
) -> Prescription:
    global _RX_COUNTER
    canvas = await _get_canvas(body.patient_id, db)
    _RX_COUNTER += 1
    rx = Prescription(
        id=f"rx-{_RX_COUNTER}",
        patient_id=body.patient_id,
        patient_name=canvas.name,
        patient_age=canvas.age,
        patient_gender=canvas.gender,
        doctor_id=_DOCTOR_ID, doctor_name=_DOCTOR_NAME, doctor_reg_no=_DOCTOR_REG_NO,
        drugs=body.drugs,
        interaction_result=body.interaction_result,
        icd10_codes=body.icd10_codes,
        diagnosis=body.diagnosis,
        status="DRAFT",
        signed_at=None,
        created_at=datetime.now(timezone.utc),
    )
    _PRESCRIPTIONS.append(rx)
    return rx


@router.patch("/prescriptions/{rx_id}/sign", response_model=Prescription)
async def sign_prescription(rx_id: str) -> Prescription:
    rx = _find_rx(rx_id)
    if not rx:
        raise HTTPException(404, "Prescription not found")
    if rx.status != "DRAFT":
        raise HTTPException(409, f"Cannot sign prescription with status {rx.status}")
    rx.status = "SIGNED"
    rx.signed_at = datetime.now(timezone.utc)
    return rx


@router.post(
    "/ipd/advise-admission", response_model=AdviseAdmissionResponse, status_code=201
)
async def advise_admission(
    body: AdviseAdmissionRequest,
    db: _AsyncSession = Depends(_get_db),
    user: _CurrentUser = Depends(_get_current_doctor),
) -> AdviseAdmissionResponse:
    """A doctor advises admission from an OPD encounter (G3, IPD-portal Phase 2).

    Queues an ``admission_requests`` row for Front Desk / IPD coordinators
    to work. Requires a real, registered ``patients`` row — the canvas's
    mock/demo patients (e.g. ``"p-101"``) have no DB row to attach a
    request to.
    """
    patient_uuid = _try_uuid(body.patient_id)
    if patient_uuid is None:
        raise HTTPException(
            400, "Advise-admission requires a registered patient, not a demo canvas id"
        )
    try:
        req = await _ipd_admission_service.create_request(
            db,
            patient_id=patient_uuid,
            requested_by=user.doctor_id,
            encounter_id=_try_uuid(body.encounter_id) if body.encounter_id else None,
            urgency=body.urgency,
            preferred_ward_type=body.preferred_ward_type,
            preferred_bed_class=body.preferred_bed_class,
            provisional_diagnosis=body.provisional_diagnosis,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return AdviseAdmissionResponse(id=str(req["id"]), status=req["status"])


@router.get("/ipd", response_model=list[IPDAdmission])
async def list_ipd_admissions(
    db: _AsyncSession = Depends(_get_db),
) -> list[IPDAdmission]:
    """List IPD admissions for the doctor portal.

    Reads the real ``admissions`` table (shared source of truth). Falls back to
    the in-memory demo seed only when no admissions exist yet.
    """
    rows = await _ipd_service.list_admissions(db)
    if rows:
        return [_db_admission_to_ipd(r) for r in rows]
    return sorted(_IPD, key=lambda a: a.admitted_at, reverse=True)


@router.get("/ipd/{admission_id}", response_model=IPDAdmissionDetail)
async def get_admission(
    admission_id: str, db: _AsyncSession = Depends(_get_db)
) -> IPDAdmissionDetail:
    uuid_id = _try_uuid(admission_id)
    if uuid_id is not None:
        detail = await _db_admission_detail(db, uuid_id)
        if detail is not None:
            return detail
    # Legacy / fallback: in-memory demo admission (e.g. "adm-1").
    adm = _find_admission(admission_id)
    if not adm:
        raise HTTPException(404, "Admission not found")
    return _build_admission_detail(adm)


@router.post("/ipd/{admission_id}/discharge", response_model=IPDAdmissionDetail)
async def discharge_patient(
    admission_id: str, body: DischargeRequest, db: _AsyncSession = Depends(_get_db)
) -> IPDAdmissionDetail:
    uuid_id = _try_uuid(admission_id)
    if uuid_id is not None:
        try:
            await _ipd_service.discharge_admission(db, uuid_id)
        except LookupError:
            pass  # not a DB admission — fall through to the in-memory seed
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        else:
            detail = await _db_admission_detail(db, uuid_id)
            assert detail is not None
            detail.discharge_summary = body.summary
            return detail

    adm = _find_admission(admission_id)
    if not adm:
        raise HTTPException(404, "Admission not found")
    if adm.status == "DISCHARGED":
        raise HTTPException(409, "Already discharged")
    adm.status = "DISCHARGED"
    adm.discharged_at = datetime.now(timezone.utc)
    detail = _build_admission_detail(adm)
    detail.discharge_summary = body.summary
    return detail


@router.post("/ai/discharge-summary")
async def stream_discharge(
    body: DischargeSummaryRequest, db: _AsyncSession = Depends(_get_db)
) -> StreamingResponse:
    # Resolve the admission from the DB first (Phase 0), then the in-memory seed.
    adm: IPDAdmission | None = None
    uuid_id = _try_uuid(body.admission_id)
    if uuid_id is not None:
        try:
            adm = _db_admission_to_ipd(await _ipd_service.get_admission(db, uuid_id))
        except LookupError:
            adm = None
    if adm is None:
        adm = _find_admission(body.admission_id)
    if not adm:
        raise HTTPException(404, "Admission not found")

    # Build the medication context: real DB meds for a DB admission, else the
    # in-memory canvas for a legacy seed admission.
    meds = "None"
    if uuid_id is not None:
        rows = (
            await db.execute(
                _select(_Medication).where(
                    _Medication.patient_id == _UUIDType(adm.patient_id),
                    _Medication.status == _MedicationStatus.active,
                )
            )
        ).scalars().all()
        if rows:
            meds = ", ".join(f"{m.name} ({m.frequency})" for m in rows)
    else:
        canvas = _CANVAS.get(adm.patient_id)
        if canvas and canvas.active_medications:
            meds = ", ".join(f"{m.name} ({m.frequency})" for m in canvas.active_medications)
    prompt = (
        f"Patient: {adm.patient_name}, {adm.patient_age}y {adm.patient_gender}\n"
        f"Ward: {adm.ward} bed {adm.bed_number}\n"
        f"Admission diagnosis: {adm.admission_diagnosis}\n"
        f"Admitted on: {adm.admitted_at.date().isoformat()}\n"
        f"Pre-admission medications: {meds}\n"
    )

    async def gen():
        try:
            from app.ai.prompts import DOCTOR_DISCHARGE_SUMMARY_SYSTEM
            client = get_llm_client()
            async for chunk in client.stream(
                system=DOCTOR_DISCHARGE_SUMMARY_SYSTEM,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=1200,
            ):
                yield _sse({"type": "token", "content": chunk})
            yield _sse({"type": "done"})
        except Exception as exc:  # noqa: BLE001
            log.warning("discharge_stream_failed", error=str(exc))
            yield _sse({"type": "error", "message": "AI service unavailable"})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Phase 5: Doctor Schedule ─────────────────────────────────────────────────
from datetime import date as _date, time as _time

ScheduleSlotStatus = Literal["AVAILABLE", "BOOKED", "BLOCKED"]
ScheduleSlotAction = Literal["AVAILABLE", "BLOCKED"]


class ScheduleSlot(BaseModel):
    id: str
    date: str
    start_time: str
    end_time: str
    status: ScheduleSlotStatus
    appointment_id: str | None = None
    patient_id: str | None = None
    patient_name: str | None = None
    chief_complaint: str | None = None
    is_emergency: bool = False
    block_reason: str | None = None


# M19.9 fix — Week View is now availability-driven and mode-separated.
# Each day carries the doctor's *declared* OPD and Teleconsult windows
# (from doctor_availability), overlaid with materialised data (opd_session
# token counters / teleconsult slot booking state).
OpdWindowStatus = Literal["PLANNED", "SCHEDULED", "ACTIVE", "CLOSED"]


class ScheduleOpdWindow(BaseModel):
    """A declared OPD window for a day, overlaid with its session counters.

    ``session_id`` is null when the session hasn't been materialised yet
    (``status="PLANNED"`` — the window is declared in My Availability but
    outside the materialisation horizon)."""
    session_id: str | None = None
    start_time: str
    end_time: str
    max_capacity: int
    tokens_issued: int = 0
    tokens_completed: int = 0
    status: OpdWindowStatus


class ScheduleTeleWindow(BaseModel):
    """A declared Teleconsult window for a day + its materialised slots.

    ``slots`` is empty when no slots have been generated for this window
    yet (the window still shows so the doctor sees their declared
    availability); ``available``/``booked``/``blocked`` summarise them."""
    start_time: str
    end_time: str
    slot_minutes: int | None = None
    slots: list[ScheduleSlot]
    available: int
    booked: int
    blocked: int


class ScheduleDay(BaseModel):
    date: str
    weekday_short: str
    is_today: bool
    is_weekend: bool
    # M19.9 fix — separated OPD + Teleconsult.
    opd_windows: list[ScheduleOpdWindow]
    teleconsult_windows: list[ScheduleTeleWindow]
    # Per-day roll-ups for the week strip.
    opd_capacity: int
    opd_booked: int
    tele_available: int
    tele_booked: int
    tele_blocked: int


class ScheduleTotals(BaseModel):
    # Teleconsult slot roll-ups (week).
    tele_available: int
    tele_booked: int
    tele_blocked: int
    # OPD token roll-ups (week).
    opd_capacity: int
    opd_booked: int


class DoctorSchedule(BaseModel):
    doctor_id: str
    doctor_name: str
    start_date: str
    end_date: str
    days: list[ScheduleDay]
    totals: ScheduleTotals


class ToggleSlotRequest(BaseModel):
    status: ScheduleSlotAction
    block_reason: str | None = None


class BlockRangeRequest(BaseModel):
    date: str
    start_time: str
    end_time: str
    reason: str = ""


# M19.9 Phase 1 — Schedule endpoints
#
# The previous implementation used an in-memory `_SCHEDULE_SLOTS` dict
# auto-filled every weekday and hard-coded `_DOCTOR_ID = "d-drsharma"`.
# That made the doctor portal show "available every day" even when the
# DB said the doctor only worked Tue/Thu/Sat — the exact discrepancy
# reported in M19.9.
#
# These endpoints now:
#   - resolve the signed-in doctor from JWT
#   - read/write the real `slots` table (filtered by doctor_id + week)
#   - respect `Doctor.available_days` (no slots seeded → day shows empty)
#   - persist BLOCKED state via `slots.is_blocked` + `slots.block_reason`
#     (migration 0012)


async def _resolve_doctor_id_and_name(
    user: _CurrentUser, db: _AsyncSession,
) -> tuple[uuid.UUID, str]:
    """Resolve the signed-in doctor's UUID + display name.

    The JWT carries ``doctor_id`` only for accounts created via the
    real staff-login flow. The demo-seed staff `drsharma` user maps to
    a real Doctor row via the seeded data, so this lookup works for
    both real and demo accounts.

    Raises ``HTTPException 403`` when the principal isn't actually a
    doctor (e.g. an admin role probing the route) — defence in depth
    on top of ``get_current_doctor``.
    """
    if user.doctor_id is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This endpoint requires a doctor account.",
        )
    doctor = (
        await db.execute(_select(_Doctor).where(_Doctor.id == user.doctor_id))
    ).scalar_one_or_none()
    if doctor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Doctor record not found")
    return doctor.id, doctor.full_name


@router.get("/schedule", response_model=DoctorSchedule)
async def get_schedule(
    start: str | None = None,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> DoctorSchedule:
    """7-day schedule view for the signed-in doctor (Mon → Sun).

    Materialises the viewed week's OPD sessions + Teleconsult slots on
    demand (idempotent) so the view always reflects the doctor's current
    availability rules before reading.
    """
    from datetime import date as _date, timedelta as _timedelta
    from app.services import opd_session_service as _opd_session_service
    from app.services import teleconsult_slot_service as _tele_slot_service

    doctor_id, doctor_name = await _resolve_doctor_id_and_name(user, db)

    base = _date.fromisoformat(start) if start else _date.today()
    monday = base - _timedelta(days=base.weekday())
    sunday = monday + _timedelta(days=6)
    await _opd_session_service.ensure_sessions_materialised(doctor_id, monday, sunday, db)
    await _tele_slot_service.ensure_teleconsult_materialised(doctor_id, monday, sunday, db)

    data = await _doctor_service.get_my_schedule(doctor_id, doctor_name, start, db)
    return DoctorSchedule.model_validate(data)


@router.patch("/schedule/slots/{slot_id}", response_model=ScheduleSlot)
async def toggle_slot(
    slot_id: uuid.UUID,
    body: ToggleSlotRequest,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> ScheduleSlot:
    """Toggle a slot between AVAILABLE and BLOCKED.

    Booked slots can't be edited — the appointment has to be cancelled
    first. Doctor can only mutate slots that belong to them.
    """
    doctor_id, _ = await _resolve_doctor_id_and_name(user, db)
    try:
        data = await _doctor_service.toggle_slot_block(
            slot_id, doctor_id, body.status, body.block_reason, db,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ScheduleSlot.model_validate(data)


class BlockResult(BaseModel):
    blocked_slot_ids: list[str]


@router.post("/schedule/block", response_model=BlockResult)
async def block_range(
    body: BlockRangeRequest,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> BlockResult:
    """Block every AVAILABLE slot inside a time range on a specific date.

    Booked slots are skipped silently — patients keep their bookings.
    """
    doctor_id, _ = await _resolve_doctor_id_and_name(user, db)
    try:
        block_date = _date.fromisoformat(body.date)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid date") from exc
    try:
        blocked = await _doctor_service.block_time_range(
            doctor_id, block_date, body.start_time, body.end_time, body.reason, db,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return BlockResult(blocked_slot_ids=blocked)


# ── Doctor availability editor (M19.9 Phase 2A) ─────────────────────────────
#
# The recurring weekly template + one-off overrides that drive how OPD
# sessions and Teleconsult slots get materialised. Mode invariants
# (OPD→max_capacity, Teleconsult→slot_duration) are validated in the
# Pydantic schemas; non-overlap + capacity-shrink + delete-with-bookings
# rules live in doctor_availability_service.
#
# See docs/dual-mode-scheduling-design.md §3 for the full contract.

from app.schemas.doctor_availability import (  # noqa: E402
    AvailabilityListResponse as _AvailabilityListResponse,
    AvailabilityOverrideCreate as _AvailabilityOverrideCreate,
    AvailabilityOverrideDetail as _AvailabilityOverrideDetail,
    AvailabilityRuleCreate as _AvailabilityRuleCreate,
    AvailabilityRuleDetail as _AvailabilityRuleDetail,
    AvailabilityRuleUpdate as _AvailabilityRuleUpdate,
)
from app.services import doctor_availability_service as _avail_service  # noqa: E402


@router.get("/me/availability", response_model=_AvailabilityListResponse)
async def list_availability(
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> _AvailabilityListResponse:
    """The signed-in doctor's weekly availability template + upcoming overrides."""
    doctor_id, _ = await _resolve_doctor_id_and_name(user, db)
    data = await _avail_service.list_availability(doctor_id, db)
    return _AvailabilityListResponse.model_validate(data)


@router.post(
    "/me/availability",
    response_model=_AvailabilityRuleDetail,
    status_code=status.HTTP_201_CREATED,
)
async def add_availability(
    body: _AvailabilityRuleCreate,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> _AvailabilityRuleDetail:
    """Add a weekly availability window. Validates non-overlap across modes."""
    doctor_id, _ = await _resolve_doctor_id_and_name(user, db)
    try:
        data = await _avail_service.add_rule(doctor_id, body, db)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _AvailabilityRuleDetail.model_validate(data)


@router.patch("/me/availability/{rule_id}", response_model=_AvailabilityRuleDetail)
async def update_availability(
    rule_id: uuid.UUID,
    body: _AvailabilityRuleUpdate,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> _AvailabilityRuleDetail:
    """Replace an availability window. Rejects lowering OPD capacity below
    already-issued tokens."""
    doctor_id, _ = await _resolve_doctor_id_and_name(user, db)
    try:
        data = await _avail_service.update_rule(doctor_id, rule_id, body, db)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _AvailabilityRuleDetail.model_validate(data)


@router.delete("/me/availability/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_availability(
    rule_id: uuid.UUID,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> None:
    """Remove an availability window. Blocked (409) if patients have
    upcoming appointments on that weekday."""
    doctor_id, _ = await _resolve_doctor_id_and_name(user, db)
    try:
        await _avail_service.delete_rule(doctor_id, rule_id, db)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.post(
    "/me/availability/overrides",
    response_model=_AvailabilityOverrideDetail,
    status_code=status.HTTP_201_CREATED,
)
async def add_override(
    body: _AvailabilityOverrideCreate,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> _AvailabilityOverrideDetail:
    """Add a one-off date-specific override (cancel a day / add a window)."""
    doctor_id, _ = await _resolve_doctor_id_and_name(user, db)
    try:
        data = await _avail_service.add_override(doctor_id, body, db)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _AvailabilityOverrideDetail.model_validate(data)


@router.delete(
    "/me/availability/overrides/{override_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_override(
    override_id: uuid.UUID,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> None:
    """Remove a date-specific override."""
    doctor_id, _ = await _resolve_doctor_id_and_name(user, db)
    try:
        await _avail_service.delete_override(doctor_id, override_id, db)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── OPD queue orchestrator (M19.9 Phase 2C) ─────────────────────────────────────
#
# The live OPD token queue the doctor works through on /doctor/queue/today.
# Drives the appointment state machine (waiting → in_consultation →
# completed / no_show) + the session lifecycle (SCHEDULED → ACTIVE → CLOSED).
# All business logic lives in doctor_queue_service; routes are transport only.
#
# See docs/dual-mode-scheduling-design.md §3 ("Doctor queue orchestrator").

from app.schemas.doctor_queue import (  # noqa: E402
    CapacityUpdateRequest as _CapacityUpdateRequest,
    CompleteRequest as _CompleteRequest,
    QueueTodayResponse as _QueueTodayResponse,
    WalkInRequest as _WalkInRequest,
    WalkInResponse as _WalkInResponse,
)
from app.services import doctor_queue_service as _queue_service  # noqa: E402


@router.get("/me/queue/today", response_model=_QueueTodayResponse)
async def get_today_queue(
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> _QueueTodayResponse:
    """Today's OPD session + live token queue for the signed-in doctor."""
    doctor_id, doctor_name = await _resolve_doctor_id_and_name(user, db)
    data = await _queue_service.get_today_queue(doctor_id, doctor_name, db)
    return _QueueTodayResponse.model_validate(data)


@router.post("/me/queue/call-next", response_model=_QueueTodayResponse)
async def queue_call_next(
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> _QueueTodayResponse:
    """Call the next waiting token into consultation."""
    doctor_id, doctor_name = await _resolve_doctor_id_and_name(user, db)
    try:
        data = await _queue_service.call_next(doctor_id, doctor_name, db)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _QueueTodayResponse.model_validate(data)


@router.post("/me/queue/complete", response_model=_QueueTodayResponse)
async def queue_complete(
    body: _CompleteRequest | None = None,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> _QueueTodayResponse:
    """Complete the token currently in consultation."""
    doctor_id, doctor_name = await _resolve_doctor_id_and_name(user, db)
    notes = body.notes if body is not None else None
    try:
        data = await _queue_service.complete_current(doctor_id, doctor_name, db, notes)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _QueueTodayResponse.model_validate(data)


@router.post("/me/queue/skip", response_model=_QueueTodayResponse)
async def queue_skip(
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> _QueueTodayResponse:
    """Mark the in-consultation token as a no-show (doesn't count toward avg)."""
    doctor_id, doctor_name = await _resolve_doctor_id_and_name(user, db)
    try:
        data = await _queue_service.skip_current(doctor_id, doctor_name, db)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _QueueTodayResponse.model_validate(data)


@router.post(
    "/me/queue/walk-in",
    response_model=_WalkInResponse,
    status_code=status.HTTP_201_CREATED,
)
async def queue_walk_in(
    body: _WalkInRequest,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> _WalkInResponse:
    """Issue a walk-in token on today's session (the only over-capacity path)."""
    doctor_id, doctor_name = await _resolve_doctor_id_and_name(user, db)
    try:
        data = await _queue_service.add_walk_in(
            doctor_id, doctor_name, db,
            patient_name=body.patient_name,
            patient_phone=body.patient_phone,
            chief_complaint=body.chief_complaint,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _WalkInResponse.model_validate(data)


@router.patch(
    "/me/queue/session/{session_id}/capacity",
    response_model=_QueueTodayResponse,
)
async def queue_update_capacity(
    session_id: uuid.UUID,
    body: _CapacityUpdateRequest,
    user: _CurrentUser = Depends(_get_current_doctor),
    db: _AsyncSession = Depends(_get_db),
) -> _QueueTodayResponse:
    """Raise/lower the live session cap. Lowering below issued tokens → 409."""
    doctor_id, _ = await _resolve_doctor_id_and_name(user, db)
    try:
        data = await _queue_service.update_capacity(
            doctor_id, session_id, body.max_capacity, db
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return _QueueTodayResponse.model_validate(data)


# ── Notifications ─────────────────────────────────────────────────────────────

NotificationType = Literal["COUNTERSIGN_NEEDED", "QUEUE_ARRIVAL", "DISCHARGE_PENDING"]


class DoctorNotification(BaseModel):
    id: str
    type: NotificationType
    title: str
    body: str
    is_read: bool = False
    created_at: datetime
    patient_id: str | None = None
    patient_name: str | None = None
    admission_id: str | None = None
    action_url: str | None = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _mins_ago(n: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(minutes=n)


# Seed notifications
_NOTIFICATIONS: list[DoctorNotification] = [
    DoctorNotification(
        id="notif-1", type="COUNTERSIGN_NEEDED",
        title="Countersignature required",
        body="Dr. K. Reddy (Resident) has submitted a SOAP note for Ramesh Kumar that needs your countersignature.",
        is_read=False, created_at=_mins_ago(12),
        patient_id="p-101", patient_name="Ramesh Kumar",
        action_url="/doctor/patients/p-101",
    ),
    DoctorNotification(
        id="notif-2", type="QUEUE_ARRIVAL",
        title="Patient arrived: Meera Patel",
        body="Token 4 — Meera Patel has checked in at the reception. Follow-up for hypertension.",
        is_read=False, created_at=_mins_ago(20),
        patient_id="p-104", patient_name="Meera Patel",
        action_url="/doctor/queue",
    ),
    DoctorNotification(
        id="notif-3", type="DISCHARGE_PENDING",
        title="Discharge pending: Geeta Devi",
        body="IPD admission adm-2 (CAP, Bed G-118) requires a discharge summary before the patient can be released.",
        is_read=False, created_at=_mins_ago(90),
        patient_id="p-201", patient_name="Geeta Devi",
        admission_id="adm-2", action_url="/doctor/ipd/adm-2",
    ),
    DoctorNotification(
        id="notif-4", type="QUEUE_ARRIVAL",
        title="Patient arrived: Vikram Yadav",
        body="Token 5 — Vikram Yadav has checked in. Palpitations on exertion.",
        is_read=True, created_at=_mins_ago(25),
        patient_id="p-105", patient_name="Vikram Yadav",
        action_url="/doctor/queue",
    ),
]


@router.get("/notifications", response_model=list[DoctorNotification])
async def list_notifications() -> list[DoctorNotification]:
    """Return last 20 notifications, newest first."""
    sorted_notifs = sorted(_NOTIFICATIONS, key=lambda n: n.created_at, reverse=True)
    return sorted_notifs[:20]


@router.patch("/notifications/read-all")
async def mark_all_notifications_read() -> dict:
    """Mark every unread notification as read."""
    updated = 0
    for n in _NOTIFICATIONS:
        if not n.is_read:
            n.is_read = True
            updated += 1
    return {"updated": updated}


@router.patch("/notifications/{notif_id}/read", response_model=DoctorNotification)
async def mark_notification_read(notif_id: str) -> DoctorNotification:
    notif = next((n for n in _NOTIFICATIONS if n.id == notif_id), None)
    if not notif:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    notif.is_read = True
    return notif


# ── Clinical Templates ────────────────────────────────────────────────────────

TemplateSpecialty = Literal[
    "GENERAL", "CARDIOLOGY", "GENERAL_MEDICINE", "ORTHOPAEDICS",
    "PAEDIATRICS", "OBSTETRICS", "NEUROLOGY", "GASTROENTEROLOGY",
    "PULMONOLOGY", "ENDOCRINOLOGY", "NEPHROLOGY", "ONCOLOGY",
    "OPHTHALMOLOGY", "ENT", "DERMATOLOGY", "PSYCHIATRY", "EMERGENCY",
]


class ClinicalTemplate(BaseModel):
    id: str
    name: str
    specialty: str
    description: str
    subjective: str
    objective: str
    assessment: str
    plan: str


_TEMPLATES: list[ClinicalTemplate] = [
    ClinicalTemplate(
        id="tpl-card-1", name="Hypertension Follow-up", specialty="CARDIOLOGY",
        description="Routine hypertension review — BP targets, medication adherence, lifestyle.",
        subjective="Patient presents for hypertension follow-up. Reports home BP readings. Enquire about headache, chest pain, dyspnoea, ankle swelling, and medication adherence.",
        objective="BP (both arms), HR, weight. CVS: S1 S2, murmurs. Peripheral oedema. Recent labs (renal function, electrolytes, lipid profile).",
        assessment="Hypertension — [controlled / suboptimal / uncontrolled]. Target organ damage assessment.",
        plan="1. Adjust antihypertensives as indicated.\n2. Salt restriction (<5 g/day), regular aerobic exercise.\n3. Repeat BP check in [4/8] weeks.\n4. Annual renal function and electrolytes.",
    ),
    ClinicalTemplate(
        id="tpl-card-2", name="Chest Pain Assessment", specialty="CARDIOLOGY",
        description="Acute and stable chest pain history framework with cardiac risk stratification.",
        subjective="Onset, duration, character, radiation (arm, jaw, back), precipitating/relieving factors, associated symptoms (diaphoresis, nausea, dyspnoea). Prior cardiac history, risk factors.",
        objective="BP, HR, SpO₂, temp. CVS: JVP, apex, S1/S2/S3/S4, murmurs, rubs. Chest auscultation. ECG findings. Troponin, CK-MB if indicated.",
        assessment="ACS (STEMI / NSTEMI / UA) vs. non-cardiac cause. TIMI/GRACE score if ACS suspected.",
        plan="1. If ACS: aspirin 300 mg + P2Y12 + anticoagulation per protocol.\n2. Serial ECG and troponin at 0/3/6 h.\n3. Cardiology consult.\n4. Risk stratification and stress testing if stable.",
    ),
    ClinicalTemplate(
        id="tpl-gm-1", name="Diabetes Type 2 Review", specialty="GENERAL_MEDICINE",
        description="Quarterly diabetes review covering glycaemic control, complications screening, and medication.",
        subjective="Symptoms of hypo/hyperglycaemia, polyuria, polydipsia. Home glucose log or CGM data. Medication adherence, diet, exercise.",
        objective="Weight, BMI, BP. HbA1c, fasting glucose. Feet inspection. Fundoscopy or recent eye exam result. Urine ACR, eGFR.",
        assessment="Type 2 DM — HbA1c [value] — [target met / above target]. Complications noted.",
        plan="1. Optimise glycaemic agents per individual target.\n2. HbA1c target <7%.\n3. Annual dilated eye exam, urine ACR, lipid profile.\n4. Foot care education. Review in 3 months.",
    ),
    ClinicalTemplate(
        id="tpl-gm-2", name="Fever — Acute Febrile Illness", specialty="GENERAL_MEDICINE",
        description="History and examination framework for acute fever in adult patients.",
        subjective="Fever duration, pattern, rigors. Associated: headache, myalgia, joint pain, rash, cough, diarrhoea, dysuria, travel history, contact history.",
        objective="Temp, BP, HR, RR, SpO₂. General: pallor, icterus, lymphadenopathy. Throat, ENT. Chest. Abdomen: tenderness, organomegaly.",
        assessment="Fever — likely [viral / bacterial / malarial / dengue / typhoid / UTI / other]. Severity assessment.",
        plan="1. CBC, CRP, blood culture ×2 if indicated.\n2. Malaria antigen / dengue NS1 if endemic area.\n3. Paracetamol 500 mg–1 g 8-hourly PRN.\n4. Adequate oral hydration.\n5. Review in 48 h or earlier if deteriorating.",
    ),
    ClinicalTemplate(
        id="tpl-ortho-1", name="Low Back Pain Assessment", specialty="ORTHOPAEDICS",
        description="Structured assessment for acute and chronic low back pain with red-flag screening.",
        subjective="Onset, duration, radiation, severity (VAS 0–10), aggravating/relieving factors, neurological symptoms. Red flags: weight loss, night pain, fever, trauma.",
        objective="Posture, gait, lumbar ROM. Tenderness (midline, paraspinal). SLR test. Neurological: lower limb power, sensation, reflexes.",
        assessment="Low back pain — [mechanical / radiculopathy / red flag suspected]. Neurological deficit: [Y/N].",
        plan="1. Reassure about natural history of mechanical LBP.\n2. NSAIDs ± muscle relaxant short-course.\n3. Physiotherapy and core-strengthening exercise.\n4. Imaging only if red flags or neuro deficit.",
    ),
    ClinicalTemplate(
        id="tpl-paed-1", name="Paediatric Fever — Under 5", specialty="PAEDIATRICS",
        description="Acute febrile illness assessment for children under 5 years.",
        subjective="Age, fever duration, temperature recorded at home. Feeding, activity, cry quality. Associated: rash, cough, rhinorrhoea, vomiting, diarrhoea. Immunisation history.",
        objective="Temp, HR, RR, SpO₂, CRT. Activity/alertness. Throat, tympanic membranes. Chest auscultation. Skin: rash description.",
        assessment="Febrile illness — [viral URTI / AOM / lower respiratory / UTI / other]. Severity: [traffic light — green / amber / red].",
        plan="1. Paracetamol 15 mg/kg/dose PRN.\n2. Encourage oral fluids.\n3. Return if high fever >5 days, rash, drowsy, poor feeding.\n4. Antibiotics only if bacterial focus confirmed. Review in 48 h.",
    ),
    ClinicalTemplate(
        id="tpl-pulm-1", name="Community-Acquired Pneumonia", specialty="PULMONOLOGY",
        description="CAP severity scoring (CURB-65) and antibiotic selection framework.",
        subjective="Cough (productive?), fever, pleuritic chest pain, dyspnoea. Duration. Immunosuppression, diabetes, smoking.",
        objective="Temp, BP, HR, RR, SpO₂. Chest: dullness, ↓ air entry, bronchial breathing. CXR consolidation. CURB-65 score.",
        assessment="Community-acquired pneumonia — CURB-65 score [0–5] — [low / moderate / high] severity.",
        plan="1. CURB-65 0–1: oral amoxicillin × 5 days; outpatient.\n2. CURB-65 2: oral or IV antibiotics; consider admission.\n3. CURB-65 ≥3: IV co-amoxiclav + azithromycin.\n4. O2 to maintain SpO₂ ≥94%.\n5. Review CXR at 6 weeks.",
    ),
    ClinicalTemplate(
        id="tpl-psych-1", name="Depression Screening", specialty="PSYCHIATRY",
        description="PHQ-9 guided depression assessment and initial management plan.",
        subjective="PHQ-9 score. Core symptoms: depressed mood, anhedonia. Neurovegetative symptoms. Precipitants, social support, substance use. Suicidal ideation.",
        objective="Appearance, affect, behaviour. Cognitive screen if indicated. Exclude organic: TFT, FBC, B12, folate.",
        assessment="Depression — PHQ-9 [score] — [minimal/mild/moderate/moderately severe/severe]. Suicidality: [Y/N].",
        plan="1. Mild: watchful waiting, behavioural activation.\n2. Moderate–severe: SSRI (escitalopram 10 mg OD).\n3. Psychiatric referral if severe or suicidal ideation.\n4. Review in 2–4 weeks.",
    ),
    ClinicalTemplate(
        id="tpl-emg-1", name="Acute Emergency Assessment", specialty="EMERGENCY",
        description="ABCDE primary survey framework for any acute emergency presentation.",
        subjective="Presenting complaint and onset. Mechanism of injury if trauma. Allergies, medications, past history, last meal (AMPLE).",
        objective="A — Airway. B — Breathing: RR, SpO₂. C — Circulation: HR, BP, CRT. D — Disability: GCS, pupils, glucose. E — Exposure: temp, rash, injuries.",
        assessment="Primary survey findings. Immediate life threats identified.",
        plan="1. Address ABCDE threats in order.\n2. 2 large-bore IV access + bloods.\n3. ECG and 12-lead interpretation.\n4. Resuscitation per protocol.\n5. Secondary survey once stabilised.",
    ),
    ClinicalTemplate(
        id="tpl-gen-1", name="Annual Health Review", specialty="GENERAL",
        description="Comprehensive annual health check covering all systems with screening targets.",
        subjective="General wellbeing, sleep, diet, exercise, alcohol, smoking, mental health screen (PHQ-2). Change in medications.",
        objective="Weight, BMI, waist circumference, BP, HR. Focused examination per age and risk.",
        assessment="Annual review — [BMI / BP / glycaemic / lipid / mental health] targets: [met / not met].",
        plan="1. Address out-of-target parameters.\n2. Update vaccinations.\n3. Screening referrals as indicated.\n4. Lifestyle counselling.\n5. Next annual review in 12 months.",
    ),
]


@router.get("/templates", response_model=list[ClinicalTemplate])
async def list_templates(specialty: str | None = None) -> list[ClinicalTemplate]:
    """Return all clinical templates, optionally filtered by specialty."""
    if specialty:
        return [t for t in _TEMPLATES if t.specialty == specialty]
    return _TEMPLATES


@router.get("/templates/{template_id}", response_model=ClinicalTemplate)
async def get_template(template_id: str) -> ClinicalTemplate:
    tpl = next((t for t in _TEMPLATES if t.id == template_id), None)
    if not tpl:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    return tpl
