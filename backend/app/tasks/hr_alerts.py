"""HR alert scanner (HR programme P3.S5 — alerts & notifications).

A daily job (also runs once at startup) that turns the HR programme's passive,
computed-on-read expiry/eligibility data into **proactive in-app
notifications**, and keeps the persisted status columns in step:

1. **Licence expiry** — transitions ``EmployeeLicense.status`` to
   ``expiring_soon`` (≤30 days out) / ``expired`` (past) and notifies the
   employee. The status column makes this idempotent — a notification fires
   only on the transition, so re-runs don't spam.
2. **Credentialing re-verification** — flips ``verified`` credentialing records
   past ``valid_until`` and ``granted`` privilege grants past ``expires_on`` to
   ``expired``, notifying on the flip.
3. **CME shortfall** — clinicians below the renewal credit target get a
   ``cme_shortfall`` nudge, guarded against repeat (skipped if one was sent in
   the last 30 days, since there's no status column to transition).

All notifications are bilingual (en + hi). The job runs in its own session and
commits once; it never raises (a broken scan must not crash the scheduler).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.database import AsyncSessionLocal

log = structlog.get_logger()

# Licence is "expiring soon" inside this many days of its expiry.
_LICENSE_WINDOW_DAYS = 30
# Don't re-nudge the same clinician about a CME shortfall within this window.
_CME_REPEAT_GUARD_DAYS = 30


async def _scan_license_expiry(db) -> int:
    from app.models.employee import Employee, EmployeeLicense, LicenseStatus
    from app.services.notification_service import enqueue_notification

    today = date.today()
    rows = (
        await db.execute(
            select(EmployeeLicense).where(EmployeeLicense.expires_on.is_not(None))
        )
    ).scalars().all()
    sent = 0
    for lic in rows:
        days = (lic.expires_on - today).days
        if days < 0 and lic.status != LicenseStatus.expired:
            lic.status = LicenseStatus.expired
            transition, event = "expired", "license_expired"
        elif 0 <= days <= _LICENSE_WINDOW_DAYS and lic.status == LicenseStatus.active:
            lic.status = LicenseStatus.expiring_soon
            transition, event = "expiring", "license_expiring"
        else:
            continue  # no transition → no (repeat) notification

        emp = await db.get(Employee, lic.employee_id)
        if emp is None or emp.user_id is None:
            continue  # only notify staff with a login identity
        label = lic.license_type.value.upper()
        if transition == "expired":
            title_en, title_hi = "Licence expired", "लाइसेंस समाप्त"
            msg_en = f"Your {label} registration expired on {lic.expires_on}. Renew to stay compliant."
            msg_hi = f"आपका {label} पंजीकरण {lic.expires_on} को समाप्त हो गया। अनुपालन हेतु नवीनीकरण करें।"
        else:
            title_en, title_hi = "Licence expiring soon", "लाइसेंस जल्द समाप्त"
            msg_en = f"Your {label} registration expires on {lic.expires_on} ({days} days). Please renew."
            msg_hi = f"आपका {label} पंजीकरण {lic.expires_on} ({days} दिन) को समाप्त होगा। कृपया नवीनीकरण करें।"
        enqueue_notification(
            db, user_id=emp.user_id, event_type=event,
            title_en=title_en, title_hi=title_hi, message_en=msg_en, message_hi=msg_hi,
            action_url="/employee/profile",
            metadata={"license_id": str(lic.id), "expires_on": str(lic.expires_on)},
        )
        sent += 1
    return sent


async def _scan_credentialing(db) -> int:
    from app.models.credentialing import (
        CredentialingRecord,
        CredentialingStatus,
        GrantStatus,
        PrivilegeGrant,
    )
    from app.models.employee import Employee
    from app.services.notification_service import enqueue_notification

    today = date.today()
    sent = 0

    recs = (
        await db.execute(
            select(CredentialingRecord).where(
                CredentialingRecord.status == CredentialingStatus.verified,
                CredentialingRecord.valid_until.is_not(None),
                CredentialingRecord.valid_until < today,
            )
        )
    ).scalars().all()
    for rec in recs:
        rec.status = CredentialingStatus.expired
        emp = await db.get(Employee, rec.employee_id)
        if emp and emp.user_id:
            enqueue_notification(
                db, user_id=emp.user_id, event_type="credentialing_due",
                title_en="Credentialing re-verification due",
                title_hi="क्रेडेंशियलिंग पुनः सत्यापन देय",
                message_en=f"Your credentialing lapsed on {rec.valid_until}. Re-verification is required.",
                message_hi=f"आपकी क्रेडेंशियलिंग {rec.valid_until} को समाप्त हुई। पुनः सत्यापन आवश्यक है।",
                action_url="/employee/credentials",
                metadata={"record_id": str(rec.id)},
            )
            sent += 1

    grants = (
        await db.execute(
            select(PrivilegeGrant).where(
                PrivilegeGrant.status == GrantStatus.granted,
                PrivilegeGrant.expires_on.is_not(None),
                PrivilegeGrant.expires_on < today,
            )
        )
    ).scalars().all()
    for g in grants:
        g.status = GrantStatus.expired
        emp = await db.get(Employee, g.employee_id)
        if emp and emp.user_id:
            enqueue_notification(
                db, user_id=emp.user_id, event_type="privilege_expiring",
                title_en="Clinical privilege expired",
                title_hi="नैदानिक विशेषाधिकार समाप्त",
                message_en=f"A clinical privilege expired on {g.expires_on}. Request a renewal via HR.",
                message_hi=f"एक नैदानिक विशेषाधिकार {g.expires_on} को समाप्त हुआ। एचआर के माध्यम से नवीनीकरण का अनुरोध करें।",
                action_url="/employee/credentials",
                metadata={"grant_id": str(g.id)},
            )
            sent += 1
    return sent


async def _scan_cme_shortfall(db) -> int:
    from app.models.employee import Employee, EmployeeLicense
    from app.models.notification import Notification, NotificationEventType
    from app.services import cme_service
    from app.services.notification_service import enqueue_notification

    # Clinicians = employees who carry a professional licence and have a login.
    emp_ids = (
        await db.execute(
            select(Employee.id).where(
                Employee.user_id.is_not(None),
                Employee.id.in_(select(EmployeeLicense.employee_id).distinct()),
            )
        )
    ).scalars().all()
    cutoff = datetime.now(timezone.utc) - timedelta(days=_CME_REPEAT_GUARD_DAYS)
    sent = 0
    for emp_id in emp_ids:
        emp = await db.get(Employee, emp_id)
        if emp is None or emp.user_id is None:
            continue
        summary = await cme_service.summary(db, emp_id)
        if summary["eligible"]:
            continue
        # Repeat guard — skip if we nudged this user recently.
        recent = (
            await db.execute(
                select(Notification.id).where(
                    Notification.user_id == emp.user_id,
                    Notification.event_type == NotificationEventType.cme_shortfall,
                    Notification.created_at >= cutoff,
                ).limit(1)
            )
        ).scalar_one_or_none()
        if recent is not None:
            continue
        shortfall = summary["shortfall"]
        enqueue_notification(
            db, user_id=emp.user_id, event_type="cme_shortfall",
            title_en="CME credits below renewal target",
            title_hi="सीएमई क्रेडिट नवीनीकरण लक्ष्य से कम",
            message_en=f"You are {shortfall} CME credits short of the renewal target. Log activities to catch up.",
            message_hi=f"आप नवीनीकरण लक्ष्य से {shortfall} सीएमई क्रेडिट कम हैं। गतिविधियाँ दर्ज कर पूर्ति करें।",
            action_url="/employee/credentials",
            metadata={"shortfall": shortfall},
        )
        sent += 1
    return sent


async def _run_hr_alerts() -> None:
    try:
        async with AsyncSessionLocal() as db:
            lic = await _scan_license_expiry(db)
            cred = await _scan_credentialing(db)
            cme = await _scan_cme_shortfall(db)
            await db.commit()
        log.info("hr_alerts_run", license=lic, credentialing=cred, cme=cme)
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("hr_alerts_failed", error=str(exc))


def register_hr_alerts(scheduler: AsyncIOScheduler) -> None:
    """Add the daily HR alert scanner (also runs once at startup)."""
    scheduler.add_job(
        _run_hr_alerts,
        "cron",
        hour=4,
        minute=0,
        id="hr_alerts",
        next_run_time=datetime.now(timezone.utc),
        replace_existing=True,
    )
    log.info("hr_alerts_registered")
