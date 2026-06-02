"""Doctor analytics recompute — rolling consultation-time average (M19.9 Phase 2E).

The last piece of dual-mode scheduling: keeps each doctor's
``doctor_analytics.avg_consultation_minutes`` honest so the OPD ETA engine
(P2B/P2C/P2D) predicts visit times from the doctor's *actual* recent pace
rather than the cold-start guess.

When it runs
------------
Synchronously inside ``doctor_queue_service.complete_current`` — right
after a consultation is marked complete, before the downstream ETA
recompute, so the just-finished consultation feeds the average that drives
everyone behind. It's a single windowed query + one upserted row (sub-50 ms),
so an in-request hook is fine (design §5).

The average
-----------
Rolling window over the doctor's **last ``settings.ETA_ROLLING_WINDOW``
(50) completed consultations**::

    avg = mean(actual_end_time − actual_start_time)  over the window

- Only ``status == completed`` rows with both timestamps count. No-shows
  (``status == no_show``) and still-running tokens are excluded by the
  filter, so a skipped patient never drags the average.
- **Cold start**: until the doctor has ``settings.ETA_MIN_SAMPLES`` (5)
  completions, the *effective* average stays at the
  ``settings.ETA_DEFAULT_MINUTES`` (10) default — see
  ``opd_booking_service._avg_consultation_minutes``, which reads the row
  this service writes and applies that rule. This service persists the raw
  rolling figure + the sample count; the cold-start gate lives in one place
  (the reader) so it can't drift.

Portability
-----------
Durations are computed in **Python** from the two timestamps — deliberately
*not* SQL ``EXTRACT(EPOCH …)`` (Postgres-only, breaks the SQLite test DB).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.appointment import Appointment, AppointmentStatus
from app.models.doctor_analytics import DoctorAnalytics

log = structlog.get_logger()

# Numeric(5,2) tops out at 999.99 — clamp so a freak duration can't overflow
# the column. Floor keeps a degenerate "instant" completion from zeroing ETAs.
_MIN_AVG = 0.5
_MAX_AVG = 999.99


async def recompute_for_doctor(doctor_id: UUID, db: AsyncSession) -> dict:
    """Recompute + persist the doctor's rolling average. Does NOT commit.

    Mutates (or creates) the ``DoctorAnalytics`` row in the current session
    so a subsequent read in the same transaction sees the fresh figure. The
    caller owns the commit (``complete_current`` commits the whole queue
    transition atomically).

    Returns ``{avg_consultation_minutes, sample_size}`` (the raw rolling
    figure — the cold-start gate is applied by the reader).
    """
    rows = (
        await db.execute(
            select(Appointment.actual_start_time, Appointment.actual_end_time)
            .where(
                Appointment.doctor_id == doctor_id,
                Appointment.status == AppointmentStatus.completed,
                Appointment.actual_start_time.is_not(None),
                Appointment.actual_end_time.is_not(None),
            )
            .order_by(Appointment.actual_end_time.desc())
            .limit(settings.ETA_ROLLING_WINDOW)
        )
    ).all()

    durations = [
        (end - start).total_seconds() / 60.0
        for start, end in rows
        if end > start  # guard against clock skew / zero-length rows
    ]
    sample_size = len(durations)
    if sample_size:
        avg = sum(durations) / sample_size
        avg = max(_MIN_AVG, min(_MAX_AVG, avg))
    else:
        avg = settings.ETA_DEFAULT_MINUTES

    analytics = (
        await db.execute(
            select(DoctorAnalytics).where(DoctorAnalytics.doctor_id == doctor_id)
        )
    ).scalar_one_or_none()
    if analytics is None:
        analytics = DoctorAnalytics(doctor_id=doctor_id)
        db.add(analytics)

    analytics.avg_consultation_minutes = Decimal(str(round(avg, 2)))
    analytics.sample_size = sample_size
    analytics.last_recomputed_at = datetime.now(timezone.utc)
    await db.flush()

    log.info(
        "doctor_analytics_recomputed",
        doctor_id=str(doctor_id),
        avg_consultation_minutes=round(avg, 2),
        sample_size=sample_size,
    )
    return {
        "avg_consultation_minutes": round(avg, 2),
        "sample_size": sample_size,
    }
