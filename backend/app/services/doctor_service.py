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

from collections import defaultdict
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment
from app.models.doctor import Doctor
from app.models.doctor_availability import (
    AvailabilityMode,
    AvailabilityOverride,
    AvailabilityOverrideAction,
    DoctorAvailability,
)
from app.models.hospital import Hospital
from app.models.opd_session import OpdSession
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


async def _availability_days_for(
    doctor_ids: list[UUID], db: AsyncSession
) -> dict[UUID, list[str]]:
    """Map each doctor → the weekdays they actually work, from their live
    ``doctor_availability`` rules (M19.9 fix).

    Returns short day names ("Mon".."Sun") ordered Mon→Sun. Batched (one
    query) so the directory list doesn't N+1. Doctors with no rules are
    absent from the result, so callers can fall back to the legacy
    ``Doctor.available_days`` column for them.
    """
    if not doctor_ids:
        return {}
    rows = (
        await db.execute(
            select(DoctorAvailability.doctor_id, DoctorAvailability.weekday)
            .where(
                DoctorAvailability.doctor_id.in_(doctor_ids),
                DoctorAvailability.is_active == True,  # noqa: E712
            )
            .distinct()
        )
    ).all()
    by_doc: dict[UUID, set[int]] = defaultdict(set)
    for did, wd in rows:
        by_doc[did].add(wd)
    return {
        did: [_WEEKDAY_SHORT[w] for w in sorted(wds)]
        for did, wds in by_doc.items()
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
    out = [_doctor_row_to_dict(r.Doctor, r.Specialty, r.Hospital) for r in rows]
    # M19.9 fix — reflect the doctor's *configured* weekdays (from
    # doctor_availability), falling back to the legacy column when a doctor
    # has no rules yet.
    days = await _availability_days_for([r.Doctor.id for r in rows], db)
    for d in out:
        derived = days.get(d["id"])
        if derived:
            d["available_days"] = derived
    return out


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
    data = _doctor_row_to_dict(row.Doctor, row.Specialty, row.Hospital)
    # M19.9 fix — available days come from the live availability rules.
    days = await _availability_days_for([row.Doctor.id], db)
    derived = days.get(row.Doctor.id)
    if derived:
        data["available_days"] = derived
    return data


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
    """7-day, mode-separated schedule view for the signed-in doctor.

    The view is **availability-driven**: for each day it resolves the
    doctor's recurring ``doctor_availability`` windows for that weekday
    (the same source the "My Availability" editor writes, plus date
    overrides), so whatever the doctor configures there is reflected here.
    Each window is then overlaid with materialised data:

    - **OPD window** ← its :class:`OpdSession` (capacity + tokens issued /
      completed + status). When no session is materialised yet (outside the
      booking horizon) the window still shows, ``status="PLANNED"``.
    - **Teleconsult window** ← the ``slots`` (mode=TELECONSULT) whose start
      falls inside it — available / booked / blocked breakdown + the slot
      list for inline block/unblock. Any slot not covered by a declared
      window is kept in an "ungrouped" window so nothing (esp. booked
      slots) ever disappears.

    ``start_iso`` is any ISO date — we snap to its week's Monday (Mon→Sun).
    """
    base = date.fromisoformat(start_iso) if start_iso else date.today()
    monday = _start_of_week_monday(base)
    sunday = monday + timedelta(days=6)
    today = date.today()

    # ── 1) Recurring availability rules, split by mode + keyed by weekday ──
    rules = (
        await db.execute(
            select(DoctorAvailability).where(
                DoctorAvailability.doctor_id == doctor_id,
                DoctorAvailability.is_active == True,  # noqa: E712
            ).order_by(DoctorAvailability.start_time.asc())
        )
    ).scalars().all()
    opd_rules_by_wd: dict[int, list[DoctorAvailability]] = defaultdict(list)
    tele_rules_by_wd: dict[int, list[DoctorAvailability]] = defaultdict(list)
    for r in rules:
        if r.mode == AvailabilityMode.OPD:
            opd_rules_by_wd[r.weekday].append(r)
        else:
            tele_rules_by_wd[r.weekday].append(r)

    # ── 2) Date-specific overrides in the window ──────────────────────────
    overrides = (
        await db.execute(
            select(AvailabilityOverride).where(
                AvailabilityOverride.doctor_id == doctor_id,
                AvailabilityOverride.override_date >= monday,
                AvailabilityOverride.override_date <= sunday,
            )
        )
    ).scalars().all()
    cancelled_dates = {
        o.override_date for o in overrides
        if o.action == AvailabilityOverrideAction.CANCEL_ALL
    }
    add_opd_by_date: dict[date, list[AvailabilityOverride]] = defaultdict(list)
    add_tele_by_date: dict[date, list[AvailabilityOverride]] = defaultdict(list)
    for o in overrides:
        if o.action != AvailabilityOverrideAction.ADD_WINDOW:
            continue
        (add_opd_by_date if o.mode == AvailabilityMode.OPD else add_tele_by_date)[
            o.override_date
        ].append(o)

    # ── 3) Materialised OPD sessions, keyed (date, start_time) ────────────
    sessions = (
        await db.execute(
            select(OpdSession).where(
                OpdSession.doctor_id == doctor_id,
                OpdSession.session_date >= monday,
                OpdSession.session_date <= sunday,
            )
        )
    ).scalars().all()
    sess_by_key = {(s.session_date, s.start_time): s for s in sessions}

    # ── 4) Teleconsult slots (+ joined appt/patient), grouped by date ─────
    rows = (
        await db.execute(
            select(Slot, Appointment, Patient)
            .outerjoin(Appointment, Slot.appointment_id == Appointment.id)
            .outerjoin(Patient, Appointment.patient_id == Patient.id)
            .where(
                Slot.doctor_id == doctor_id,
                Slot.date >= monday,
                Slot.date <= sunday,
                Slot.mode == AvailabilityMode.TELECONSULT,
            )
            .order_by(Slot.date.asc(), Slot.start_time.asc())
        )
    ).all()
    slots_by_date: dict[date, list[tuple[Slot, dict[str, Any]]]] = defaultdict(list)
    for row in rows:
        slots_by_date[row.Slot.date].append(
            (row.Slot, _slot_to_dict(row.Slot, row.Appointment, row.Patient))
        )

    def _opd_window(start_t, end_t, fallback_cap: int, sess: OpdSession | None) -> dict:
        if sess is not None:
            return {
                "session_id": str(sess.id),
                "start_time": sess.start_time.strftime("%H:%M"),
                "end_time": sess.end_time.strftime("%H:%M"),
                "max_capacity": sess.max_capacity,
                "tokens_issued": sess.tokens_issued,
                "tokens_completed": sess.tokens_completed,
                "status": sess.status.value,
            }
        return {
            "session_id": None,
            "start_time": start_t.strftime("%H:%M"),
            "end_time": end_t.strftime("%H:%M"),
            "max_capacity": fallback_cap,
            "tokens_issued": 0,
            "tokens_completed": 0,
            "status": "PLANNED",
        }

    days = []
    t_avail = t_booked = t_blocked = opd_cap = opd_bk = 0

    for i in range(7):
        d = monday + timedelta(days=i)
        iso = d.isoformat()
        wd = d.weekday()
        cancelled = d in cancelled_dates

        # ── OPD windows ──
        opd_windows: list[dict] = []
        used_sess_keys: set = set()
        if not cancelled:
            for rule in opd_rules_by_wd.get(wd, []):
                sess = sess_by_key.get((d, rule.start_time))
                if sess is not None:
                    used_sess_keys.add((d, rule.start_time))
                opd_windows.append(_opd_window(rule.start_time, rule.end_time, rule.max_capacity or 0, sess))
        for ow in add_opd_by_date.get(d, []):
            sess = sess_by_key.get((d, ow.start_time))
            if sess is not None:
                used_sess_keys.add((d, ow.start_time))
            opd_windows.append(_opd_window(ow.start_time, ow.end_time, ow.max_capacity or 0, sess))
        # Surface any materialised session on this date not tied to a rule
        # (e.g. the rule was edited after materialisation) so reality shows.
        for s in sessions:
            if s.session_date == d and (d, s.start_time) not in used_sess_keys:
                opd_windows.append(_opd_window(s.start_time, s.end_time, s.max_capacity, s))

        # ── Teleconsult windows ──
        day_slots = slots_by_date.get(d, [])
        used_slot_ids: set = set()
        tele_windows: list[dict] = []
        tele_rules = [] if cancelled else list(tele_rules_by_wd.get(wd, []))

        def _make_tele_window(start_t, end_t, slot_minutes, members: list[dict]) -> dict:
            av = sum(1 for s in members if s["status"] == "AVAILABLE")
            bk = sum(1 for s in members if s["status"] == "BOOKED")
            bl = sum(1 for s in members if s["status"] == "BLOCKED")
            return {
                "start_time": start_t.strftime("%H:%M") if hasattr(start_t, "strftime") else start_t,
                "end_time": end_t.strftime("%H:%M") if hasattr(end_t, "strftime") else end_t,
                "slot_minutes": slot_minutes,
                "slots": members,
                "available": av, "booked": bk, "blocked": bl,
            }

        for rule in tele_rules:
            members = []
            for slot, sd in day_slots:
                if slot.id in used_slot_ids:
                    continue
                if rule.start_time <= slot.start_time < rule.end_time:
                    members.append(sd); used_slot_ids.add(slot.id)
            tele_windows.append(
                _make_tele_window(rule.start_time, rule.end_time, rule.slot_duration_minutes, members)
            )
        for ow in add_tele_by_date.get(d, []):
            members = []
            for slot, sd in day_slots:
                if slot.id in used_slot_ids:
                    continue
                if ow.start_time <= slot.start_time < ow.end_time:
                    members.append(sd); used_slot_ids.add(slot.id)
            tele_windows.append(
                _make_tele_window(ow.start_time, ow.end_time, ow.slot_duration_minutes, members)
            )
        # Any slots not covered by a declared window — keep them visible.
        leftover = [(slot, sd) for slot, sd in day_slots if slot.id not in used_slot_ids]
        if leftover:
            members = [sd for _, sd in leftover]
            start_t = min(slot.start_time for slot, _ in leftover)
            end_t = max(slot.end_time for slot, _ in leftover)
            tele_windows.append(_make_tele_window(start_t, end_t, None, members))

        # ── per-day roll-ups ──
        day_opd_cap = sum(w["max_capacity"] for w in opd_windows)
        day_opd_bk = sum(w["tokens_issued"] for w in opd_windows)
        day_t_av = sum(w["available"] for w in tele_windows)
        day_t_bk = sum(w["booked"] for w in tele_windows)
        day_t_bl = sum(w["blocked"] for w in tele_windows)

        opd_cap += day_opd_cap; opd_bk += day_opd_bk
        t_avail += day_t_av; t_booked += day_t_bk; t_blocked += day_t_bl

        days.append({
            "date": iso,
            "weekday_short": _WEEKDAY_SHORT[wd],
            "is_today": iso == today.isoformat(),
            "is_weekend": wd >= 5,
            "opd_windows": opd_windows,
            "teleconsult_windows": tele_windows,
            "opd_capacity": day_opd_cap,
            "opd_booked": day_opd_bk,
            "tele_available": day_t_av,
            "tele_booked": day_t_bk,
            "tele_blocked": day_t_bl,
        })

    return {
        "doctor_id": str(doctor_id),
        "doctor_name": doctor_name,
        "start_date": days[0]["date"],
        "end_date": days[-1]["date"],
        "days": days,
        "totals": {
            "tele_available": t_avail,
            "tele_booked": t_booked,
            "tele_blocked": t_blocked,
            "opd_capacity": opd_cap,
            "opd_booked": opd_bk,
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
