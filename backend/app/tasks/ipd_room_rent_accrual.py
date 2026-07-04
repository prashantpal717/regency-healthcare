"""Nightly IPD room-rent accrual job (G7).

Today the billing desk hand-posts bed charges daily. This job automates
that: for every currently-admitted patient with an open `bed_assignments`
row (a bed with a resolved tariff, per G4/bed_class_tariffs) and an open
billing account, it posts one room-rent :class:`Charge` per day — skipping
admissions whose account already carries a charge for today (idempotent
against manual re-runs / process restarts).

Reconciliation against hand-posted charges alongside this job is a pilot
concern (see docs/ipd-portal-design.md §10 risks) — not handled here.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import func, select

from app.database import AsyncSessionLocal

log = structlog.get_logger()


async def _accrue() -> None:
    # Import inside the job so a slow/broken import can't block scheduler start.
    from app.models.billing_account import (
        BillingAccount,
        BillingAccountStatus,
        Charge,
        ChargeSource,
    )
    from app.models.invoice import LineItemCategory
    from app.models.ipd import Admission, AdmissionStatus, BedAssignment
    from app.services.billing.account_service import post_charge

    try:
        posted = 0
        today = date.today()
        today_start = datetime.combine(today, time.min, tzinfo=timezone.utc)
        today_end = today_start + timedelta(days=1)

        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    select(Admission, BedAssignment)
                    .join(BedAssignment, BedAssignment.admission_id == Admission.id)
                    .where(
                        Admission.status == AdmissionStatus.admitted,
                        Admission.billing_account_id.isnot(None),
                        BedAssignment.released_at.is_(None),
                        BedAssignment.tariff_item_id.isnot(None),
                    )
                )
            ).all()

            for adm, assignment in rows:
                account = await db.get(BillingAccount, adm.billing_account_id)
                if account is None or account.status != BillingAccountStatus.open:
                    continue

                already_posted = await db.scalar(
                    select(func.count(Charge.id)).where(
                        Charge.account_id == account.id,
                        Charge.source == ChargeSource.ipd,
                        Charge.category == LineItemCategory.room,
                        Charge.created_at >= today_start,
                        Charge.created_at < today_end,
                    )
                )
                if already_posted:
                    continue

                await post_charge(
                    db,
                    account,
                    source=ChargeSource.ipd,
                    category=LineItemCategory.room,
                    description=f"Room rent — {today.isoformat()}",
                    tariff_id=assignment.tariff_item_id,
                    quantity=1,
                )
                posted += 1

            await db.commit()
        log.info("ipd_room_rent_accrual_run", posted=posted, date=today.isoformat())
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("ipd_room_rent_accrual_failed", error=str(exc))


def register_ipd_room_rent_accrual(scheduler: AsyncIOScheduler) -> None:
    """Add the nightly room-rent accrual job (also runs once at startup)."""
    scheduler.add_job(
        _accrue,
        "cron",
        hour=1,
        minute=0,
        id="ipd_room_rent_accrual",
        next_run_time=datetime.now(timezone.utc),
        replace_existing=True,
    )
    log.info("ipd_room_rent_accrual_registered")
