"""Nightly EDD reminder job (IPD portal Phase 3).

Doctors set an admission's expected discharge date (EDD) via `PATCH
/api/ipd/admissions/{id}/edd`; the command-centre dashboard already
surfaces "expected today/tomorrow" counts. This job closes the loop: every
morning it notifies the IPD coordinators of admissions whose EDD falls
today, so clearance-gate follow-up (nursing/pharmacy/lab/billing) starts
before the family arrives. Idempotent within the same day (skips an
admission that already has a same-day reminder on file).
"""

from __future__ import annotations

from datetime import date, datetime, time, timezone

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.database import AsyncSessionLocal

log = structlog.get_logger()


def _admission_url(admission_id) -> str:
    return f"/ipd/admissions/{admission_id}"


async def _remind() -> None:
    # Import inside the job so a slow/broken import can't block scheduler start.
    from app.models.ipd import Admission, AdmissionStatus
    from app.models.notification import Notification, NotificationEventType
    from app.models.user import User, UserRole
    from app.services import notification_service

    try:
        today = date.today()
        today_start = datetime.combine(today, time.min, tzinfo=timezone.utc)

        async with AsyncSessionLocal() as db:
            admissions = (
                await db.execute(
                    select(Admission).where(
                        Admission.status == AdmissionStatus.admitted,
                        Admission.expected_discharge_at.isnot(None),
                    )
                )
            ).scalars().all()
            due_today = [
                a for a in admissions if a.expected_discharge_at.date() == today
            ]
            if not due_today:
                return

            coordinators = (
                await db.execute(
                    select(User).where(
                        User.role == UserRole.ipd_coordinator, User.is_active.is_(True)
                    )
                )
            ).scalars().all()
            if not coordinators:
                return

            sent = 0
            for adm in due_today:
                url = _admission_url(adm.id)
                already = await db.scalar(
                    select(Notification.id)
                    .where(
                        Notification.event_type == NotificationEventType.ipd_edd_reminder,
                        Notification.action_url == url,
                        Notification.created_at >= today_start,
                    )
                    .limit(1)
                )
                if already is not None:
                    continue
                for coordinator in coordinators:
                    await notification_service.create_notification(
                        coordinator.id,
                        NotificationEventType.ipd_edd_reminder.value,
                        title_en="Discharge expected today",
                        message_en=(
                            f"Admission {adm.admission_no or adm.id} has an expected "
                            "discharge date of today — start clearance follow-up."
                        ),
                        db=db,
                        action_url=url,
                    )
                sent += 1
        log.info("ipd_edd_reminder_run", admissions_notified=sent, date=today.isoformat())
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("ipd_edd_reminder_failed", error=str(exc))


def register_ipd_edd_reminder(scheduler: AsyncIOScheduler) -> None:
    """Add the daily EDD reminder job (also runs once at startup)."""
    scheduler.add_job(
        _remind,
        "cron",
        hour=7,
        minute=0,
        id="ipd_edd_reminder",
        next_run_time=datetime.now(timezone.utc),
        replace_existing=True,
    )
    log.info("ipd_edd_reminder_registered")
