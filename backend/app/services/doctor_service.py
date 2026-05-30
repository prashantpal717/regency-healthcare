"""Doctor listing and availability service.

Handles doctor directory queries (filter by specialty, hospital, city,
name) and time-slot lookups for the appointment booking flow.

- ``list_doctors()`` — paginated list with optional filters, joins
  specialty + hospital for display data.
- ``get_doctor()`` — single profile.
- ``get_availability()`` — all future un-booked slots.
- ``get_slots_for_date()`` — slots for a specific date.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.patient import Patient
from app.models.slot import Slot
from app.models.specialty import Specialty


def _doctor_row_to_dict(doc: Doctor, spec: Specialty, hosp: Hospital) -> dict[str, Any]:
    return {
        "id": doc.id,
        "full_name": doc.full_name,
        "qualification": doc.qualification,
        "experience_years": doc.experience_years,
        "photo_initials": doc.photo_initials,
        "consultation_fee_inr": doc.consultation_fee_inr,
        "rating": doc.rating,
        "total_reviews": doc.total_reviews,
        "is_active": doc.is_active,
        "specialty_id": doc.specialty_id,
        "specialty_name_en": spec.name_en,
        "specialty_name_hi": spec.name_hi,
        "specialty_slug": spec.slug,
        "hospital_id": doc.hospital_id,
        "hospital_name_en": hosp.name_en,
        "hospital_city": hosp.city,
        "available_days": doc.available_days,
        "languages": doc.languages,
        "bio_en": doc.bio_en,
        "bio_hi": doc.bio_hi,
        "registration_number": doc.registration_number,
    }


def _apply_doctor_filters(q, specialty, hospital, city, name):
    """Shared WHERE-clause builder used by both ``list_doctors`` and
    ``count_doctors`` so the filtered result count always matches the
    paginated rows the client sees.
    """
    q = q.where(Doctor.is_active.is_(True))
    if specialty:
        # The frontend sends the human-readable English name (e.g.
        # "Cardiology") because the dropdown options use the display label
        # as their value. Older internal callers may still pass the slug
        # ("cardiology"). Accept either by OR-ing on slug AND a
        # case-insensitive name match — costs one extra index lookup but
        # makes the API forgiving for both UI and admin scripts.
        q = q.where(
            (Specialty.slug == specialty) | (Specialty.name_en.ilike(specialty))
        )
    if hospital:
        q = q.where(Hospital.slug == hospital)
    if city:
        q = q.where(Hospital.city.ilike(f"%{city}%"))
    if name:
        q = q.where(Doctor.full_name.ilike(f"%{name}%"))
    return q


# Supported sort orders. Kept as a small lookup so the router can validate
# the query param without re-defining magic strings, and so adding new modes
# (e.g. "experience") later is a one-line change.
_SORT_CLAUSES = {
    "name": Doctor.full_name.asc(),
    "rating": Doctor.rating.desc(),
    "experience": Doctor.experience_years.desc(),
}


async def list_doctors(
    db: AsyncSession,
    specialty: str | None = None,
    hospital: str | None = None,
    city: str | None = None,
    name: str | None = None,
    page: int = 1,
    size: int = 1000,
    sort: str = "name",
) -> list[dict[str, Any]]:
    q = (
        select(Doctor, Specialty, Hospital)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .join(Hospital, Doctor.hospital_id == Hospital.id)
    )
    q = _apply_doctor_filters(q, specialty, hospital, city, name)
    # Default ordering is alphabetical (full_name asc) so the directory grid
    # paginates predictably — "Dr. Abhijeet…" on page 1, "Dr. Vikram…" on the
    # last page. Older callers can opt back into rating sort via ?sort=rating.
    order_clause = _SORT_CLAUSES.get(sort, _SORT_CLAUSES["name"])
    q = q.order_by(order_clause).offset((page - 1) * size).limit(size)

    rows = (await db.execute(q)).all()
    return [_doctor_row_to_dict(r.Doctor, r.Specialty, r.Hospital) for r in rows]


async def count_doctors(
    db: AsyncSession,
    specialty: str | None = None,
    hospital: str | None = None,
    city: str | None = None,
    name: str | None = None,
) -> int:
    """Return the total number of doctors matching the same filters as
    ``list_doctors`` (no pagination). The router exposes this through the
    ``X-Total-Count`` response header so the frontend can render an
    accurate page count next to the directory grid.
    """
    q = (
        select(func.count(Doctor.id))
        .select_from(Doctor)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .join(Hospital, Doctor.hospital_id == Hospital.id)
    )
    q = _apply_doctor_filters(q, specialty, hospital, city, name)
    return int((await db.execute(q)).scalar() or 0)


async def get_doctor(doctor_id: UUID, db: AsyncSession) -> dict[str, Any] | None:
    row = (
        await db.execute(
            select(Doctor, Specialty, Hospital)
            .join(Specialty, Doctor.specialty_id == Specialty.id)
            .join(Hospital, Doctor.hospital_id == Hospital.id)
            .where(Doctor.id == doctor_id)
        )
    ).one_or_none()
    if not row:
        return None
    return _doctor_row_to_dict(row.Doctor, row.Specialty, row.Hospital)


async def get_availability(doctor_id: UUID, db: AsyncSession) -> list[Slot]:
    today = date.today()
    end_date = today + timedelta(days=14)
    return list(
        (
            await db.execute(
                select(Slot)
                .where(
                    Slot.doctor_id == doctor_id,
                    Slot.date >= today,
                    Slot.date <= end_date,
                    Slot.is_booked.is_(False),
                )
                .order_by(Slot.date, Slot.start_time)
            )
        ).scalars().all()
    )


async def get_slots_for_date(
    doctor_id: UUID, slot_date: date, db: AsyncSession
) -> list[Slot]:
    return list(
        (
            await db.execute(
                select(Slot)
                .where(Slot.doctor_id == doctor_id, Slot.date == slot_date)
                .order_by(Slot.start_time)
            )
        ).scalars().all()
    )


async def get_doctor_queue(
    doctor_id: UUID, target_date: date, db: AsyncSession
) -> list[dict[str, Any]]:
    """Return the doctor's appointments for a single day as dicts.

    Shape matches :class:`AppointmentSummary` (denormalised joins to
    Doctor / Specialty / Hospital) so the router can ``model_validate``
    each row without a second query pass. Cancelled appointments are
    excluded; both ``confirmed`` and ``completed`` rows are included so
    the morning queue and the day's history live in one list.
    """
    from app.models.appointment import Appointment, AppointmentStatus
    from app.models.hospital import Hospital
    from app.models.specialty import Specialty

    rows = (
        await db.execute(
            select(Appointment, Doctor, Specialty, Hospital)
            .join(Doctor, Appointment.doctor_id == Doctor.id)
            .join(Specialty, Doctor.specialty_id == Specialty.id)
            .join(Hospital, Appointment.hospital_id == Hospital.id)
            .where(
                Appointment.doctor_id == doctor_id,
                Appointment.appointment_date == target_date,
                Appointment.status != AppointmentStatus.cancelled,
            )
            .order_by(Appointment.appointment_time)
        )
    ).all()

    return [
        {
            "id": r.Appointment.id,
            "doctor_id": r.Appointment.doctor_id,
            "doctor_name": r.Doctor.full_name,
            "specialty_name_en": r.Specialty.name_en,
            "hospital_name_en": r.Hospital.name_en,
            "type": r.Appointment.type.value,
            "status": r.Appointment.status.value,
            "appointment_date": r.Appointment.appointment_date,
            "appointment_time": r.Appointment.appointment_time,
            "chief_complaint": r.Appointment.chief_complaint,
        }
        for r in rows
    ]


# ── Doctor portal schedule (M19.9 Phase 1) ──────────────────────────
#
# Replaces the in-memory `_SCHEDULE_SLOTS` mock that used to back the
# `/api/doctor/schedule` endpoints. Now reads the real `slots` +
# `appointments` tables filtered by the signed-in doctor.
#
# The slot state machine (see `models/slot.py`):
#     AVAILABLE — is_booked=False, is_blocked=False
#     BOOKED    — is_booked=True  (+ appointment_id set)
#     BLOCKED   — is_blocked=True (+ block_reason)
# is_booked and is_blocked are mutually exclusive at the service layer.


_WEEKDAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _start_of_week_monday(d: date) -> date:
    """Mon=0..Sun=6 → snap to the Monday of d's week."""
    return d - timedelta(days=d.weekday())


def _slot_to_dict(
    slot: Slot, appt: Appointment | None = None, patient: Patient | None = None,
) -> dict[str, Any]:
    """Map a Slot row (and optional joined Appointment/Patient) to the
    ScheduleSlot wire shape that the doctor portal UI already expects."""
    if slot.is_booked and appt is not None:
        status = "BOOKED"
        block_reason = None
    elif slot.is_blocked:
        status = "BLOCKED"
        block_reason = slot.block_reason
    else:
        status = "AVAILABLE"
        block_reason = None

    return {
        "id":              str(slot.id),
        "date":            slot.date.isoformat(),
        "start_time":      slot.start_time.strftime("%H:%M"),
        "end_time":        slot.end_time.strftime("%H:%M"),
        "status":          status,
        "appointment_id":  str(appt.id) if appt else None,
        "patient_id":      str(patient.id) if patient else None,
        "patient_name":    patient.full_name if patient else None,
        "chief_complaint": appt.chief_complaint if appt else None,
        "is_emergency":    False,  # AppointmentType doesn't track this; flag in M19.9-P2
        "block_reason":    block_reason,
    }


async def get_my_schedule(
    doctor_id: UUID, doctor_name: str, start_iso: str | None, db: AsyncSession,
) -> dict[str, Any]:
    """7-day schedule view for the signed-in doctor.

    Returns the same shape the doctor portal UI was already consuming
    (DoctorSchedule / ScheduleDay / ScheduleSlot / ScheduleTotals) so
    the frontend doesn't change. The numbers now come from the real
    ``slots`` + ``appointments`` tables instead of the M19.9-P0 in-
    memory mock.

    ``start_iso`` is any ISO date — we snap to its week's Monday and
    return Mon → Sun.
    """
    base = date.fromisoformat(start_iso) if start_iso else date.today()
    monday = _start_of_week_monday(base)
    sunday = monday + timedelta(days=6)
    today = date.today()

    # Pull every slot for this doctor across the 7-day window, plus
    # any joined appointment + patient so we can label booked slots
    # with the patient's name without N+1 queries.
    rows = (
        await db.execute(
            select(Slot, Appointment, Patient)
            .outerjoin(Appointment, Slot.appointment_id == Appointment.id)
            .outerjoin(Patient, Appointment.patient_id == Patient.id)
            .where(
                Slot.doctor_id == doctor_id,
                Slot.date >= monday,
                Slot.date <= sunday,
            )
            .order_by(Slot.date.asc(), Slot.start_time.asc())
        )
    ).all()

    by_date: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        slot_dict = _slot_to_dict(row.Slot, row.Appointment, row.Patient)
        by_date.setdefault(slot_dict["date"], []).append(slot_dict)

    days = []
    total = available = booked = blocked = 0
    for i in range(7):
        d = monday + timedelta(days=i)
        iso = d.isoformat()
        slots = by_date.get(iso, [])
        av = bk = bl = 0
        for s in slots:
            total += 1
            if s["status"] == "AVAILABLE":
                available += 1; av += 1
            elif s["status"] == "BOOKED":
                booked += 1; bk += 1
            else:
                blocked += 1; bl += 1
        days.append({
            "date":            iso,
            "weekday_short":   _WEEKDAY_SHORT[d.weekday()],
            "is_today":        iso == today.isoformat(),
            "is_weekend":      d.weekday() >= 5,
            "slots":           slots,
            "available_count": av,
            "booked_count":    bk,
            "blocked_count":   bl,
        })

    return {
        "doctor_id":   str(doctor_id),
        "doctor_name": doctor_name,
        "start_date":  days[0]["date"],
        "end_date":    days[-1]["date"],
        "days":        days,
        "totals":      {
            "total":     total,
            "available": available,
            "booked":    booked,
            "blocked":   blocked,
        },
    }


async def toggle_slot_block(
    slot_id: UUID, doctor_id: UUID, status: str, block_reason: str | None, db: AsyncSession,
) -> dict[str, Any]:
    """Toggle a slot between AVAILABLE and BLOCKED.

    Raises:
        LookupError:    when the slot doesn't exist or doesn't belong to this doctor.
        PermissionError: when the slot is BOOKED (cancel the appointment first).
        ValueError:     when ``status`` isn't ``"AVAILABLE"`` or ``"BLOCKED"``.
    """
    slot = (
        await db.execute(select(Slot).where(Slot.id == slot_id))
    ).scalar_one_or_none()
    if slot is None or slot.doctor_id != doctor_id:
        raise LookupError("Slot not found")
    if slot.is_booked:
        raise PermissionError("Cannot edit a booked slot. Cancel the appointment first.")

    if status == "BLOCKED":
        slot.is_blocked = True
        slot.block_reason = (block_reason or "Blocked").strip() or "Blocked"
    elif status == "AVAILABLE":
        slot.is_blocked = False
        slot.block_reason = None
    else:
        raise ValueError(f"Invalid status: {status!r}")

    await db.commit()
    await db.refresh(slot)

    # Re-fetch the joined appointment so the response matches /schedule's
    # ScheduleSlot shape (defensive — booked slots can't be toggled here,
    # so appt should be None, but the shared mapper handles both).
    return _slot_to_dict(slot)


async def block_time_range(
    doctor_id: UUID, slot_date: date, start_time: str, end_time: str,
    reason: str, db: AsyncSession,
) -> list[str]:
    """Block every AVAILABLE slot for this doctor inside the half-open
    interval ``[start_time, end_time)`` on ``slot_date``.

    Returns the list of newly-blocked slot IDs (as strings) so the UI
    can refresh the affected cells.

    Raises ``ValueError`` for bad time ranges. Booked slots are skipped
    silently — patients keep their bookings.
    """
    if end_time <= start_time:
        raise ValueError("end_time must be after start_time")

    rows = (
        await db.execute(
            select(Slot).where(
                Slot.doctor_id == doctor_id,
                Slot.date == slot_date,
                Slot.is_booked == False,  # noqa: E712 — SQLAlchemy column expr
            )
        )
    ).scalars().all()

    reason_clean = (reason or "Blocked").strip() or "Blocked"
    blocked_ids: list[str] = []
    for s in rows:
        st = s.start_time.strftime("%H:%M")
        if start_time <= st < end_time:
            s.is_blocked = True
            s.block_reason = reason_clean
            blocked_ids.append(str(s.id))

    if blocked_ids:
        await db.commit()
    return blocked_ids
