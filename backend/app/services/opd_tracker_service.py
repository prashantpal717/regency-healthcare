"""OPD live-tracker snapshot (M19.9 Phase 2D).

Backs ``GET /api/appointments/{id}/tracker`` — the one-shot REST snapshot
the patient tracker page (`/portal/appointments/[id]`) loads first, before
attaching to the SSE stream for live updates.

A snapshot answers "where am I in the queue right now?":

    your token            — the patient's token number
    now serving           — the session's current_serving_token (null = idle)
    position in queue      — people still ahead of you (0 once you're called)
    estimated visit time   — live ETA (recomputed by the orchestrator)
    eta minutes remaining  — minutes until that ETA (floored at 0)
    session status         — SCHEDULED / ACTIVE / CLOSED

Teleconsult (slot-based) appointments have no token; the snapshot returns
``is_opd=False`` so the UI can fall back to the normal appointment view.
"""

from __future__ import annotations

from datetime import datetime, timezone
from math import ceil
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment, AppointmentStatus
from app.models.doctor import Doctor
from app.models.opd_session import OpdSession

# Tokens still "in play" — used to count who's genuinely ahead of you.
_LIVE = (AppointmentStatus.waiting, AppointmentStatus.in_consultation)


async def get_tracker_snapshot(appointment_id: UUID, db: AsyncSession) -> dict:
    """One-shot tracker snapshot for an appointment.

    Raises ``LookupError`` if the appointment doesn't exist.
    """
    appt = (
        await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    ).scalar_one_or_none()
    if appt is None:
        raise LookupError("Appointment not found")

    doctor = (
        await db.execute(select(Doctor).where(Doctor.id == appt.doctor_id))
    ).scalar_one_or_none()
    doctor_name = doctor.full_name if doctor else ""

    # Non-OPD (Teleconsult / legacy slot) → no token queue to track.
    if appt.session_id is None or appt.token_number is None:
        return {
            "appointment_id": str(appt.id),
            "is_opd": False,
            "status": appt.status.value,
            "doctor_name": doctor_name,
            "token_number": None,
            "current_serving_token": None,
            "position_in_queue": None,
            "estimated_visit_time": None,
            "eta_minutes_remaining": None,
            "session_id": None,
            "session_status": None,
            "session_date": appt.appointment_date.isoformat(),
        }

    session = (
        await db.execute(select(OpdSession).where(OpdSession.id == appt.session_id))
    ).scalar_one_or_none()

    # People still ahead of you = live tokens with a lower number.
    ahead = 0
    if appt.status == AppointmentStatus.waiting:
        ahead = (
            await db.execute(
                select(Appointment).where(
                    Appointment.session_id == appt.session_id,
                    Appointment.status.in_(_LIVE),
                    Appointment.token_number < appt.token_number,
                )
            )
        ).scalars().all()
        ahead = len(ahead)

    eta_minutes_remaining = None
    if appt.estimated_visit_time is not None and appt.status == AppointmentStatus.waiting:
        delta = appt.estimated_visit_time - datetime.now(timezone.utc)
        eta_minutes_remaining = max(0, ceil(delta.total_seconds() / 60))

    return {
        "appointment_id": str(appt.id),
        "is_opd": True,
        "status": appt.status.value,
        "doctor_name": doctor_name,
        "token_number": appt.token_number,
        "current_serving_token": session.current_serving_token if session else None,
        "position_in_queue": ahead,
        "estimated_visit_time": (
            appt.estimated_visit_time.isoformat() if appt.estimated_visit_time else None
        ),
        "eta_minutes_remaining": eta_minutes_remaining,
        "session_id": str(appt.session_id),
        "session_status": session.status.value if session else None,
        "session_date": appt.appointment_date.isoformat(),
    }
