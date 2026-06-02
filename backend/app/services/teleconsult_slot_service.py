"""Teleconsult slot materialisation (M19.9 schedule fix).

The Teleconsult mirror of :mod:`app.services.opd_session_service`. Turns a
doctor's recurring weekly Teleconsult availability
(:class:`~app.models.doctor_availability.DoctorAvailability`,
mode=TELECONSULT) into concrete dated :class:`~app.models.slot.Slot` rows
of the **declared length** (``slot_duration_minutes``) that patients can
book — and that the doctor's Week View shows.

Why this exists
---------------
Before this, Teleconsult slots came only from the legacy seed, which used a
fixed 30-minute cadence spanning 09:00–16:30 — completely ignoring the
windows + durations the doctor sets in "My Availability" (e.g. 16:00–18:00
@ 15-min, or 16:00–19:00 @ 10-min). So the schedule showed stale,
wrong-length slots. This service makes the slots match the rules.

What it does per date
---------------------
1. Resolve the declared Teleconsult windows (recurring rules for the
   weekday + ``ADD_WINDOW`` overrides; nothing on ``CANCEL_ALL`` dates).
2. **Remove stale slots** — delete existing TELECONSULT slots that fall
   outside every declared window, *but only if they're free* (never delete
   a booked or doctor-blocked slot; those are preserved as-is).
3. **Generate** the missing slots inside each window at the declared
   ``slot_duration_minutes`` cadence, deduped on ``(date, start_time)``.

Idempotent — re-running creates 0 and removes 0 once aligned.
"""

from __future__ import annotations

from datetime import date as date_cls, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.doctor import Doctor
from app.models.doctor_availability import (
    AvailabilityMode,
    AvailabilityOverride,
    AvailabilityOverrideAction,
    DoctorAvailability,
)
from app.models.slot import Slot

log = structlog.get_logger()

_DEFAULT_SLOT_MINUTES = 15


async def _materialise_teleconsult_for_doctor(
    doctor_id: UUID,
    from_date: date_cls,
    to_date: date_cls,
    db: AsyncSession,
) -> tuple[int, int]:
    """Align Teleconsult slots to the doctor's rules in [from_date, to_date].

    Returns ``(created, removed)``. Does NOT commit — the caller owns the
    transaction boundary.
    """
    tele_rules = (
        await db.execute(
            select(DoctorAvailability).where(
                DoctorAvailability.doctor_id == doctor_id,
                DoctorAvailability.mode == AvailabilityMode.TELECONSULT,
                DoctorAvailability.is_active == True,  # noqa: E712
            )
        )
    ).scalars().all()

    overrides = (
        await db.execute(
            select(AvailabilityOverride).where(
                AvailabilityOverride.doctor_id == doctor_id,
                AvailabilityOverride.override_date >= from_date,
                AvailabilityOverride.override_date <= to_date,
            )
        )
    ).scalars().all()
    cancelled_dates = {
        o.override_date for o in overrides
        if o.action == AvailabilityOverrideAction.CANCEL_ALL
    }
    add_windows = [
        o for o in overrides
        if o.action == AvailabilityOverrideAction.ADD_WINDOW
        and o.mode == AvailabilityMode.TELECONSULT
    ]

    existing = (
        await db.execute(
            select(Slot).where(
                Slot.doctor_id == doctor_id,
                Slot.mode == AvailabilityMode.TELECONSULT,
                Slot.date >= from_date,
                Slot.date <= to_date,
            )
        )
    ).scalars().all()
    existing_by_date: dict[date_cls, list[Slot]] = {}
    for s in existing:
        existing_by_date.setdefault(s.date, []).append(s)

    created = removed = 0
    day = from_date
    while day <= to_date:
        # Declared windows for this date: (start, end, slot_minutes).
        windows: list[tuple] = []
        if day not in cancelled_dates:
            for r in tele_rules:
                if r.weekday == day.weekday():
                    windows.append((r.start_time, r.end_time, r.slot_duration_minutes))
        for ow in add_windows:
            if ow.override_date == day:
                windows.append((ow.start_time, ow.end_time, ow.slot_duration_minutes))

        day_slots = existing_by_date.get(day, [])

        def _in_a_window(t) -> bool:
            return any(ws <= t < we for ws, we, _ in windows)

        # 1) Remove stale FREE slots outside every declared window.
        kept_starts: set = set()
        for s in day_slots:
            if s.is_booked or s.is_blocked:
                kept_starts.add(s.start_time)          # preserve, and don't regen
                continue
            if _in_a_window(s.start_time):
                kept_starts.add(s.start_time)          # already correct
            else:
                await db.delete(s)
                removed += 1

        # 2) Generate missing slots inside each window at the declared cadence.
        for ws, we, dur in windows:
            step = dur or _DEFAULT_SLOT_MINUTES
            cursor = datetime.combine(day, ws)
            end_dt = datetime.combine(day, we)
            while cursor + timedelta(minutes=step) <= end_dt:
                st = cursor.time()
                if st not in kept_starts:
                    db.add(Slot(
                        doctor_id=doctor_id, date=day,
                        start_time=st,
                        end_time=(cursor + timedelta(minutes=step)).time(),
                        is_booked=False, is_blocked=False,
                        mode=AvailabilityMode.TELECONSULT,
                    ))
                    kept_starts.add(st)
                    created += 1
                cursor += timedelta(minutes=step)

        day += timedelta(days=1)

    return created, removed


async def ensure_teleconsult_materialised(
    doctor_id: UUID,
    from_date: date_cls,
    to_date: date_cls,
    db: AsyncSession,
) -> tuple[int, int]:
    """On-demand top-up for one doctor. Commits. Returns (created, removed)."""
    created, removed = await _materialise_teleconsult_for_doctor(
        doctor_id, from_date, to_date, db
    )
    if created or removed:
        await db.commit()
    return created, removed


async def materialise_all_teleconsult(db: AsyncSession, days: int | None = None) -> tuple[int, int]:
    """Nightly sweep — align Teleconsult slots for every doctor over the
    forward window. Commits once. Returns (total_created, total_removed)."""
    horizon_days = days if days is not None else settings.OPD_SESSION_WINDOW_DAYS
    today = date_cls.today()
    end = today + timedelta(days=horizon_days)

    doctor_ids = (await db.execute(select(Doctor.id))).scalars().all()
    total_created = total_removed = 0
    for did in doctor_ids:
        c, r = await _materialise_teleconsult_for_doctor(did, today, end, db)
        total_created += c
        total_removed += r
    await db.commit()
    log.info(
        "teleconsult_slots_materialised",
        doctors=len(doctor_ids), created=total_created, removed=total_removed,
    )
    return total_created, total_removed
