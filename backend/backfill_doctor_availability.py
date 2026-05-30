"""Idempotent backfill — doctor availability + analytics + OPD sessions.

M19.9 Phase 2A. Mirrors the standalone pattern of ``seed_pharmacy.py``:
runs against the EXISTING doctor set (including the 245 real onboarded
doctors that ``seed.py`` refuses to wipe), creating the dual-mode
scheduling rows only where they're missing. Safe to re-run.

For each doctor:
  - DoctorAnalytics cold-start row (avg 10 min, n=0) — if absent.
  - DoctorAvailability windows derived from ``Doctor.available_days``:
    per working weekday, one OPD window (09:00-11:00, cap 30) + one
    Teleconsult window (16:00-18:00, 15-min slots) — if the doctor has
    no availability rows yet.
  - OpdSession rows materialised for the next 14 days on working
    weekdays (09:00-11:00, cap 30) — skipping any that already exist.

Run:
    docker compose exec backend python backfill_doctor_availability.py
"""

from __future__ import annotations

import asyncio
from datetime import date, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.models.doctor import Doctor
from app.models.doctor_analytics import DoctorAnalytics
from app.models.doctor_availability import AvailabilityMode, DoctorAvailability
from app.models.opd_session import OpdSession, OpdSessionStatus

_DAY_NAME_TO_WEEKDAY = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}

OPD_START, OPD_END, OPD_CAP = time(9, 0), time(11, 0), 30
TELE_START, TELE_END, TELE_DUR = time(16, 0), time(18, 0), 15
SESSION_WINDOW_DAYS = 14


async def backfill(db: AsyncSession) -> None:
    doctors = (await db.execute(select(Doctor))).scalars().all()
    today = date.today()

    n_analytics = n_avail = n_sessions = 0

    for doc in doctors:
        # 1. Analytics cold-start row.
        has_analytics = (
            await db.execute(
                select(func.count(DoctorAnalytics.doctor_id)).where(
                    DoctorAnalytics.doctor_id == doc.id
                )
            )
        ).scalar()
        if not has_analytics:
            db.add(DoctorAnalytics(doctor_id=doc.id))
            n_analytics += 1

        working_weekdays = sorted(
            _DAY_NAME_TO_WEEKDAY[d_]
            for d_ in (doc.available_days or [])
            if d_ in _DAY_NAME_TO_WEEKDAY
        )

        # 2. Availability windows — only if the doctor has none yet.
        has_avail = (
            await db.execute(
                select(func.count(DoctorAvailability.id)).where(
                    DoctorAvailability.doctor_id == doc.id
                )
            )
        ).scalar()
        if not has_avail:
            for wd in working_weekdays:
                db.add(DoctorAvailability(
                    doctor_id=doc.id, weekday=wd, mode=AvailabilityMode.OPD,
                    start_time=OPD_START, end_time=OPD_END,
                    slot_duration_minutes=None, max_capacity=OPD_CAP, is_active=True,
                ))
                db.add(DoctorAvailability(
                    doctor_id=doc.id, weekday=wd, mode=AvailabilityMode.TELECONSULT,
                    start_time=TELE_START, end_time=TELE_END,
                    slot_duration_minutes=TELE_DUR, max_capacity=None, is_active=True,
                ))
                n_avail += 2

        # 3. OPD sessions for the next 14 days (skip existing).
        existing_dates = set(
            (await db.execute(
                select(OpdSession.session_date).where(
                    OpdSession.doctor_id == doc.id,
                    OpdSession.session_date >= today,
                    OpdSession.start_time == OPD_START,
                )
            )).scalars().all()
        )
        for offset in range(SESSION_WINDOW_DAYS):
            sdate = today + timedelta(days=offset)
            if sdate.weekday() in working_weekdays and sdate not in existing_dates:
                db.add(OpdSession(
                    doctor_id=doc.id, session_date=sdate,
                    start_time=OPD_START, end_time=OPD_END,
                    max_capacity=OPD_CAP, tokens_issued=0, tokens_completed=0,
                    status=OpdSessionStatus.SCHEDULED,
                ))
                n_sessions += 1

    await db.commit()
    print(
        f"✓ Backfill complete: {n_analytics} analytics rows, {n_avail} availability "
        f"windows, {n_sessions} OPD sessions across {len(doctors)} doctors."
    )


async def main() -> None:
    async with AsyncSessionLocal() as db:
        await backfill(db)


if __name__ == "__main__":
    asyncio.run(main())
