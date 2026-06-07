"""Leave-balance accrual job (HR programme S2).

Idempotently ensures every active employee has a current-year
:class:`LeaveBalance` row for each active leave type, allocated from the
type's annual quota. Runs daily (and once at startup) so balances exist for
newly-onboarded staff and at year rollover. ``used`` is never touched here —
only missing allocations are created (see ``leave_service._ensure_balance``).

This is the S2 "accrual-lite"; full monthly/pro-rata accrual is a later
refinement (see ``docs/employee-hr-erp-portal-design.md`` §6).
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.database import AsyncSessionLocal

log = structlog.get_logger()


async def _accrue() -> None:
    # Import inside the job so a slow/broken import can't block scheduler start.
    from app.models.employee import Employee
    from app.models.leave import LeaveType
    from app.services.leave_service import _ensure_balance

    try:
        year = date.today().year
        created = 0
        async with AsyncSessionLocal() as db:
            types = (
                (await db.execute(select(LeaveType).where(LeaveType.is_active.is_(True))))
                .scalars()
                .all()
            )
            emp_ids = (
                (await db.execute(select(Employee.id).where(Employee.is_active.is_(True))))
                .scalars()
                .all()
            )
            for emp_id in emp_ids:
                for lt in types:
                    bal = await _ensure_balance(db, emp_id, lt, year)
                    if bal.used == 0 and bal.allocated == lt.annual_quota:
                        created += 1
            await db.commit()
        log.info("leave_accrual_run", year=year, ensured=created)
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("leave_accrual_failed", error=str(exc))


def register_leave_accrual(scheduler: AsyncIOScheduler) -> None:
    """Add the daily leave-balance accrual job (also runs once at startup)."""
    scheduler.add_job(
        _accrue,
        "cron",
        hour=3,
        minute=0,
        id="leave_accrual",
        next_run_time=datetime.now(timezone.utc),
        replace_existing=True,
    )
    log.info("leave_accrual_registered")
