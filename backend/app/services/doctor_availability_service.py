"""Doctor availability service — dual-mode scheduling (M19.9 Phase 2A).

Owns the doctor's weekly availability template + one-off overrides. Pure
business logic over typed inputs; routers in ``doctor_portal.py`` translate
the domain exceptions to HTTP.

The two rules that matter here:

1. **Non-overlap (across modes).** For a single doctor + weekday, no two
   ``[start_time, end_time)`` windows may overlap — an OPD window and a
   Teleconsult window on the same day cannot share any minute. Enforced
   in :func:`_assert_no_overlap`.

2. **Capacity is the doctor's call.** Lowering an OPD rule's ``max_capacity``
   is rejected if a materialised future :class:`OpdSession` has already
   issued more tokens than the new cap — you can't un-issue a patient's
   token. Enforced in :func:`update_rule`.

Domain exceptions (per ``services/CLAUDE.md``):
- ``ValueError``      → 400 (bad window / overlap / capacity shrink)
- ``LookupError``     → 404 (rule/override not found or not this doctor's)
- ``PermissionError`` → 409 (delete blocked by existing bookings)
"""

from __future__ import annotations

from datetime import date as date_cls, datetime, time, timezone
from uuid import UUID

import structlog
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment, AppointmentStatus
from app.models.doctor_availability import (
    AvailabilityMode,
    AvailabilityOverride,
    AvailabilityOverrideAction,
    DoctorAvailability,
)
from app.models.opd_session import OpdSession

log = structlog.get_logger()


# ── Helpers ─────────────────────────────────────────────────────────


def _parse_hhmm(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


def _fmt_hhmm(t: time) -> str:
    return t.strftime("%H:%M")


def _windows_overlap(a_start: time, a_end: time, b_start: time, b_end: time) -> bool:
    """Half-open overlap test: [a_start, a_end) ∩ [b_start, b_end) ≠ ∅."""
    return a_start < b_end and b_start < a_end


async def _assert_no_overlap(
    db: AsyncSession,
    doctor_id: UUID,
    weekday: int,
    start: time,
    end: time,
    exclude_id: UUID | None = None,
) -> None:
    """Raise ValueError if [start, end) overlaps any existing active rule
    for this doctor on this weekday (across BOTH modes)."""
    rows = (
        await db.execute(
            select(DoctorAvailability).where(
                DoctorAvailability.doctor_id == doctor_id,
                DoctorAvailability.weekday == weekday,
                DoctorAvailability.is_active == True,  # noqa: E712
            )
        )
    ).scalars().all()
    for r in rows:
        if exclude_id is not None and r.id == exclude_id:
            continue
        if _windows_overlap(start, end, r.start_time, r.end_time):
            raise ValueError(
                f"Window {_fmt_hhmm(start)}-{_fmt_hhmm(end)} overlaps an existing "
                f"{r.mode.value} window {_fmt_hhmm(r.start_time)}-{_fmt_hhmm(r.end_time)} "
                f"on the same weekday."
            )


def _rule_to_dict(r: DoctorAvailability) -> dict:
    return {
        "id": r.id,
        "weekday": r.weekday,
        "mode": r.mode.value,
        "start_time": _fmt_hhmm(r.start_time),
        "end_time": _fmt_hhmm(r.end_time),
        "slot_duration_minutes": r.slot_duration_minutes,
        "max_capacity": r.max_capacity,
        "is_active": r.is_active,
    }


def _override_to_dict(o: AvailabilityOverride) -> dict:
    return {
        "id": o.id,
        "override_date": o.override_date.isoformat(),
        "action": o.action.value,
        "mode": o.mode.value if o.mode else None,
        "start_time": _fmt_hhmm(o.start_time) if o.start_time else None,
        "end_time": _fmt_hhmm(o.end_time) if o.end_time else None,
        "slot_duration_minutes": o.slot_duration_minutes,
        "max_capacity": o.max_capacity,
        "reason": o.reason,
    }


# ── Reads ───────────────────────────────────────────────────────────


async def list_availability(doctor_id: UUID, db: AsyncSession) -> dict:
    """The doctor's weekly template + upcoming (>= today) overrides."""
    rules = (
        await db.execute(
            select(DoctorAvailability)
            .where(DoctorAvailability.doctor_id == doctor_id)
            .order_by(DoctorAvailability.weekday.asc(), DoctorAvailability.start_time.asc())
        )
    ).scalars().all()
    overrides = (
        await db.execute(
            select(AvailabilityOverride)
            .where(
                AvailabilityOverride.doctor_id == doctor_id,
                AvailabilityOverride.override_date >= date_cls.today(),
            )
            .order_by(AvailabilityOverride.override_date.asc())
        )
    ).scalars().all()
    return {
        "rules": [_rule_to_dict(r) for r in rules],
        "overrides": [_override_to_dict(o) for o in overrides],
    }


# ── Writes — rules ──────────────────────────────────────────────────


async def add_rule(doctor_id: UUID, payload, db: AsyncSession) -> dict:
    """Add a weekly availability window. ``payload`` is a validated
    ``AvailabilityRuleCreate`` (mode invariants already checked there)."""
    start = _parse_hhmm(payload.start_time)
    end = _parse_hhmm(payload.end_time)
    await _assert_no_overlap(db, doctor_id, payload.weekday, start, end)

    rule = DoctorAvailability(
        doctor_id=doctor_id,
        weekday=payload.weekday,
        mode=AvailabilityMode(payload.mode),
        start_time=start,
        end_time=end,
        slot_duration_minutes=payload.slot_duration_minutes,
        max_capacity=payload.max_capacity,
        is_active=True,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    log.info("availability_rule_added", doctor_id=str(doctor_id), weekday=payload.weekday, mode=payload.mode)
    return _rule_to_dict(rule)


async def update_rule(doctor_id: UUID, rule_id: UUID, payload, db: AsyncSession) -> dict:
    """Full-replace an existing rule. Re-validates non-overlap (excluding
    itself) and, for OPD, rejects lowering ``max_capacity`` below the
    tokens already issued in any future materialised session."""
    rule = (
        await db.execute(select(DoctorAvailability).where(DoctorAvailability.id == rule_id))
    ).scalar_one_or_none()
    if rule is None or rule.doctor_id != doctor_id:
        raise LookupError("Availability rule not found")

    start = _parse_hhmm(payload.start_time)
    end = _parse_hhmm(payload.end_time)
    await _assert_no_overlap(db, doctor_id, payload.weekday, start, end, exclude_id=rule_id)

    # Capacity-shrink guard: can't lower below tokens already issued in
    # any future session materialised from this rule's window.
    if payload.mode == "OPD" and payload.max_capacity is not None:
        max_issued = (
            await db.execute(
                select(func.max(OpdSession.tokens_issued)).where(
                    OpdSession.doctor_id == doctor_id,
                    OpdSession.session_date >= date_cls.today(),
                    OpdSession.start_time == rule.start_time,
                )
            )
        ).scalar()
        if max_issued is not None and payload.max_capacity < max_issued:
            raise ValueError(
                f"Cannot lower capacity to {payload.max_capacity}: "
                f"{max_issued} tokens are already issued for an upcoming session."
            )

    rule.weekday = payload.weekday
    rule.mode = AvailabilityMode(payload.mode)
    rule.start_time = start
    rule.end_time = end
    rule.slot_duration_minutes = payload.slot_duration_minutes
    rule.max_capacity = payload.max_capacity
    await db.commit()
    await db.refresh(rule)
    log.info("availability_rule_updated", doctor_id=str(doctor_id), rule_id=str(rule_id))
    return _rule_to_dict(rule)


async def delete_rule(doctor_id: UUID, rule_id: UUID, db: AsyncSession) -> None:
    """Remove a rule. Blocked (PermissionError → 409) if any future
    appointment exists on the affected weekday — the doctor must
    reschedule/cancel those patients first (locked design decision:
    block-removal-if-bookings)."""
    rule = (
        await db.execute(select(DoctorAvailability).where(DoctorAvailability.id == rule_id))
    ).scalar_one_or_none()
    if rule is None or rule.doctor_id != doctor_id:
        raise LookupError("Availability rule not found")

    # Any future, non-cancelled appointment on this weekday for this doctor?
    future = (
        await db.execute(
            select(func.count(Appointment.id)).where(
                Appointment.doctor_id == doctor_id,
                Appointment.appointment_date >= date_cls.today(),
                Appointment.status.notin_([AppointmentStatus.cancelled, AppointmentStatus.no_show]),
                # weekday() can't run in SQL portably; we filter by date >= today
                # and check weekday in Python below.
            )
        )
    ).scalar()
    if future:
        # Refine: only block if a future appt actually falls on this weekday.
        appts = (
            await db.execute(
                select(Appointment.appointment_date).where(
                    Appointment.doctor_id == doctor_id,
                    Appointment.appointment_date >= date_cls.today(),
                    Appointment.status.notin_(
                        [AppointmentStatus.cancelled, AppointmentStatus.no_show]
                    ),
                )
            )
        ).scalars().all()
        if any(d.weekday() == rule.weekday for d in appts):
            raise PermissionError(
                "Cannot remove this window — patients have upcoming appointments "
                "on this weekday. Reschedule or cancel them first."
            )

    await db.delete(rule)
    await db.commit()
    log.info("availability_rule_deleted", doctor_id=str(doctor_id), rule_id=str(rule_id))


# ── Writes — overrides ──────────────────────────────────────────────


async def add_override(doctor_id: UUID, payload, db: AsyncSession) -> dict:
    """Add a date-specific override (validated ``AvailabilityOverrideCreate``)."""
    o = AvailabilityOverride(
        doctor_id=doctor_id,
        override_date=date_cls.fromisoformat(payload.override_date),
        action=AvailabilityOverrideAction(payload.action),
        mode=AvailabilityMode(payload.mode) if payload.mode else None,
        start_time=_parse_hhmm(payload.start_time) if payload.start_time else None,
        end_time=_parse_hhmm(payload.end_time) if payload.end_time else None,
        slot_duration_minutes=payload.slot_duration_minutes,
        max_capacity=payload.max_capacity,
        reason=payload.reason,
    )
    db.add(o)
    await db.commit()
    await db.refresh(o)
    log.info("availability_override_added", doctor_id=str(doctor_id), date=payload.override_date, action=payload.action)
    return _override_to_dict(o)


async def delete_override(doctor_id: UUID, override_id: UUID, db: AsyncSession) -> None:
    o = (
        await db.execute(select(AvailabilityOverride).where(AvailabilityOverride.id == override_id))
    ).scalar_one_or_none()
    if o is None or o.doctor_id != doctor_id:
        raise LookupError("Override not found")
    await db.delete(o)
    await db.commit()
    log.info("availability_override_deleted", doctor_id=str(doctor_id), override_id=str(override_id))
