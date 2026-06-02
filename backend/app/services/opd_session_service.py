"""OPD session materialisation (M19.9 Phase 2B).

Turns a doctor's recurring weekly OPD availability
(:class:`~app.models.doctor_availability.DoctorAvailability`, mode=OPD)
into concrete dated :class:`~app.models.opd_session.OpdSession` rows that
patients can actually take tokens against.

Two entry points:

- :func:`ensure_sessions_materialised` — on-demand top-up for a single
  doctor over a date window. Called by ``GET /api/doctors/{id}/sessions``
  so a doctor who just configured availability has bookable sessions
  immediately, with no wait for the nightly job. Idempotent.

- :func:`materialise_all` — sweep every doctor over the forward window.
  Run nightly by the APScheduler job in ``app/tasks/opd_materialiser.py``
  so the bookable horizon keeps rolling forward.

Override handling
-----------------
A doctor's date-specific :class:`AvailabilityOverride` wins over the
recurring template for that date:

- ``CANCEL_ALL``  → no sessions are materialised for that date (and any
  already-materialised future SCHEDULED session with no tokens issued is
  closed — we never delete a session that has bookings).
- ``ADD_WINDOW`` (mode=OPD) → an extra session is materialised for that
  date from the override's window.

Idempotency
-----------
A session is uniquely keyed by ``(doctor_id, session_date, start_time)``
(DB unique constraint). We skip dates that already have a session at that
start time, so re-running never duplicates.
"""

from __future__ import annotations

from datetime import date as date_cls, timedelta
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
from app.models.opd_session import OpdSession, OpdSessionStatus

log = structlog.get_logger()


async def _materialise_for_doctor(
    doctor_id: UUID,
    from_date: date_cls,
    to_date: date_cls,
    db: AsyncSession,
) -> int:
    """Create missing OPD sessions for one doctor in [from_date, to_date].

    Returns the number of sessions created. Does NOT commit — the caller
    owns the transaction boundary (so a bulk sweep commits once).
    """
    # The doctor's recurring OPD windows, keyed by weekday.
    opd_rules = (
        await db.execute(
            select(DoctorAvailability).where(
                DoctorAvailability.doctor_id == doctor_id,
                DoctorAvailability.mode == AvailabilityMode.OPD,
                DoctorAvailability.is_active == True,  # noqa: E712
            )
        )
    ).scalars().all()

    # Date-specific overrides in the window.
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
        o.override_date for o in overrides if o.action == AvailabilityOverrideAction.CANCEL_ALL
    }
    add_windows = [
        o for o in overrides
        if o.action == AvailabilityOverrideAction.ADD_WINDOW and o.mode == AvailabilityMode.OPD
    ]

    # Existing sessions in the window (objects — we both dedup on and
    # reconcile them below).
    existing_sessions = (
        await db.execute(
            select(OpdSession).where(
                OpdSession.doctor_id == doctor_id,
                OpdSession.session_date >= from_date,
                OpdSession.session_date <= to_date,
            )
        )
    ).scalars().all()
    existing = {(s.session_date, s.start_time) for s in existing_sessions}

    created = 0
    day = from_date
    while day <= to_date:
        if day not in cancelled_dates:
            # Recurring windows for this weekday.
            for rule in opd_rules:
                if rule.weekday == day.weekday() and (day, rule.start_time) not in existing:
                    db.add(OpdSession(
                        doctor_id=doctor_id, session_date=day,
                        start_time=rule.start_time, end_time=rule.end_time,
                        max_capacity=rule.max_capacity or 0,
                        tokens_issued=0, tokens_completed=0,
                        status=OpdSessionStatus.SCHEDULED,
                    ))
                    existing.add((day, rule.start_time))
                    created += 1
        # Override-added windows for this exact date.
        for ow in add_windows:
            if ow.override_date == day and (day, ow.start_time) not in existing:
                db.add(OpdSession(
                    doctor_id=doctor_id, session_date=day,
                    start_time=ow.start_time, end_time=ow.end_time,
                    max_capacity=ow.max_capacity or 0,
                    tokens_issued=0, tokens_completed=0,
                    status=OpdSessionStatus.SCHEDULED,
                ))
                existing.add((day, ow.start_time))
                created += 1
        day += timedelta(days=1)

    # CANCEL_ALL: close future empty SCHEDULED sessions on cancelled dates
    # (never touch sessions that already have tokens issued).
    if cancelled_dates:
        to_close = (
            await db.execute(
                select(OpdSession).where(
                    OpdSession.doctor_id == doctor_id,
                    OpdSession.session_date.in_(cancelled_dates),
                    OpdSession.status == OpdSessionStatus.SCHEDULED,
                    OpdSession.tokens_issued == 0,
                )
            )
        ).scalars().all()
        for s in to_close:
            s.status = OpdSessionStatus.CLOSED

    # Reconcile — close future empty SCHEDULED sessions that no longer match
    # any current rule/override (the doctor edited their availability, e.g.
    # dropped a weekday or moved a window). This self-heals the public OPD
    # picker so it only shows the days the doctor currently offers. Sessions
    # with tokens issued are never touched.
    today = date_cls.today()
    rule_starts_by_wd: dict[int, set] = {}
    for rule in opd_rules:
        rule_starts_by_wd.setdefault(rule.weekday, set()).add(rule.start_time)
    addwin_keys = {(o.override_date, o.start_time) for o in add_windows}
    for s in existing_sessions:
        if s.status != OpdSessionStatus.SCHEDULED or s.tokens_issued > 0:
            continue
        if s.session_date < today:
            continue
        matches_rule = (
            s.session_date not in cancelled_dates
            and s.start_time in rule_starts_by_wd.get(s.session_date.weekday(), set())
        )
        matches_override = (s.session_date, s.start_time) in addwin_keys
        if not matches_rule and not matches_override:
            s.status = OpdSessionStatus.CLOSED

    return created


async def ensure_sessions_materialised(
    doctor_id: UUID,
    from_date: date_cls,
    to_date: date_cls,
    db: AsyncSession,
) -> int:
    """On-demand top-up + reconcile for one doctor. Commits. Returns count created.

    Always commits: besides creating sessions, the reconcile pass may close
    orphaned sessions (availability changed) without bumping ``created``, so
    a conditional commit would drop those status changes. SQLAlchemy no-ops
    the commit when nothing actually changed.
    """
    created = await _materialise_for_doctor(doctor_id, from_date, to_date, db)
    await db.commit()
    return created


async def materialise_all(db: AsyncSession, days: int | None = None) -> int:
    """Nightly sweep — materialise sessions for every doctor over the
    forward window. Commits once. Returns total sessions created."""
    horizon_days = days if days is not None else settings.OPD_SESSION_WINDOW_DAYS
    today = date_cls.today()
    end = today + timedelta(days=horizon_days)

    doctor_ids = (await db.execute(select(Doctor.id))).scalars().all()
    total = 0
    for did in doctor_ids:
        total += await _materialise_for_doctor(did, today, end, db)
    await db.commit()
    log.info("opd_sessions_materialised", doctors=len(doctor_ids), created=total)
    return total
