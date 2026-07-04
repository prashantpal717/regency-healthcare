"""IPD command-centre aggregates (subset of G10 — census/occupancy/EDD queues).

Feeds ``GET /api/ipd/dashboard``: the house-wide KPI row every benchmarked
platform (Epic Grand Central, Oracle Health Capacity Management) puts in
front of bed-managers and Front Desk, now including census and a trailing
30-day ALOS (Phase 3). LAMA rate and bed-turnover TAT reports remain future
Reports-tab work per ``docs/ipd-portal-design.md`` §3.1.

Design (per ``services/CLAUDE.md``): read-only aggregates, no domain
mutations, so no ``ValueError``/``LookupError`` surface here.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ipd import (
    Admission,
    AdmissionRequest,
    AdmissionRequestStatus,
    AdmissionStatus,
    Bed,
    BedStatus,
    HousekeepingTask,
    HousekeepingTaskStatus,
    Ward,
)


def _day_bounds(d: date) -> tuple[datetime, datetime]:
    start = datetime.combine(d, time.min, tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


async def dashboard(db: AsyncSession, *, hospital_id: UUID | None = None) -> dict[str, Any]:
    """House-wide census/occupancy/EDD KPI row, optionally scoped to a hospital."""
    bed_stmt = select(Bed.status, func.count()).where(Bed.is_active.is_(True))
    if hospital_id is not None:
        bed_stmt = bed_stmt.join(Ward, Bed.ward_id == Ward.id).where(
            Ward.hospital_id == hospital_id
        )
    counts = {
        str(getattr(s, "value", s)): n
        for s, n in (await db.execute(bed_stmt.group_by(Bed.status))).all()
    }
    total_beds = sum(counts.values())
    occupied = counts.get(BedStatus.occupied.value, 0)
    vacant = counts.get(BedStatus.vacant.value, 0)
    cleaning = counts.get(BedStatus.cleaning.value, 0)
    blocked = counts.get(BedStatus.blocked.value, 0)

    today = date.today()
    today_start, today_end = _day_bounds(today)
    tomorrow_start, tomorrow_end = _day_bounds(today + timedelta(days=1))

    adm_stmt = select(func.count(Admission.id)).where(
        Admission.admitted_at >= today_start, Admission.admitted_at < today_end
    )
    if hospital_id is not None:
        adm_stmt = adm_stmt.where(Admission.hospital_id == hospital_id)
    admissions_today = await db.scalar(adm_stmt) or 0

    def _edd_count_stmt(start: datetime, end: datetime):
        stmt = select(func.count(Admission.id)).where(
            Admission.status == AdmissionStatus.admitted,
            Admission.expected_discharge_at >= start,
            Admission.expected_discharge_at < end,
        )
        if hospital_id is not None:
            stmt = stmt.where(Admission.hospital_id == hospital_id)
        return stmt

    expected_today = await db.scalar(_edd_count_stmt(today_start, today_end)) or 0
    expected_tomorrow = await db.scalar(_edd_count_stmt(tomorrow_start, tomorrow_end)) or 0

    pending_requests = await db.scalar(
        select(func.count(AdmissionRequest.id)).where(
            AdmissionRequest.status == AdmissionRequestStatus.requested
        )
    ) or 0

    pending_housekeeping = await db.scalar(
        select(func.count(HousekeepingTask.id)).where(
            HousekeepingTask.status != HousekeepingTaskStatus.done
        )
    ) or 0

    census_stmt = select(func.count(Admission.id)).where(
        Admission.status == AdmissionStatus.admitted
    )
    if hospital_id is not None:
        census_stmt = census_stmt.where(Admission.hospital_id == hospital_id)
    census = await db.scalar(census_stmt) or 0

    alos_days = await _average_length_of_stay(db, hospital_id=hospital_id, window_days=30)

    return {
        "hospital_id": hospital_id,
        "total_beds": total_beds,
        "occupied_beds": occupied,
        "vacant_beds": vacant,
        "cleaning_beds": cleaning,
        "blocked_beds": blocked,
        "occupancy_pct": round((occupied / total_beds) * 100, 1) if total_beds else 0.0,
        "admissions_today": admissions_today,
        "expected_discharges_today": expected_today,
        "expected_discharges_tomorrow": expected_tomorrow,
        "pending_admission_requests": pending_requests,
        "pending_housekeeping_tasks": pending_housekeeping,
        "census": census,
        "alos_days": alos_days,
    }


async def _average_length_of_stay(
    db: AsyncSession, *, hospital_id: UUID | None, window_days: int
) -> float:
    """Mean stay length (days) over admissions discharged in the trailing
    ``window_days`` — computed in Python (not SQL date-diff) to stay
    portable across SQLite (tests) and Postgres (prod)."""
    window_start = datetime.now(timezone.utc) - timedelta(days=window_days)
    stmt = select(Admission.admitted_at, Admission.discharged_at).where(
        Admission.status == AdmissionStatus.discharged,
        Admission.discharged_at.isnot(None),
        Admission.discharged_at >= window_start,
    )
    if hospital_id is not None:
        stmt = stmt.where(Admission.hospital_id == hospital_id)
    rows = (await db.execute(stmt)).all()
    if not rows:
        return 0.0
    total_days = sum(
        (discharged - admitted).total_seconds() / 86400 for admitted, discharged in rows
    )
    return round(total_days / len(rows), 1)
