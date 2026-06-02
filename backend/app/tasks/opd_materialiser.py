"""OPD session materialiser — nightly rolling top-up (M19.9 Phase 2B).

Registers a daily APScheduler job onto the shared scheduler (created in
``metrics_jitter.start_scheduler``) that calls
``opd_session_service.materialise_all`` so the bookable OPD-session
horizon keeps rolling forward as days pass — without this, the seeded
14-day window would shrink to nothing.

Wired from ``main.py``'s lifespan via :func:`register_opd_materialiser`
right after the scheduler starts. The job also runs once at startup
(``next_run_time=now``) so a fresh boot has a full window immediately.

Idempotent — ``materialise_all`` skips dates that already have a session,
so the startup run + the nightly run never duplicate.
"""

from __future__ import annotations

from datetime import datetime, timezone

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.database import AsyncSessionLocal

log = structlog.get_logger()


async def _materialise() -> None:
    # Import inside the job so a slow/broken service import can't block
    # scheduler startup (matches the metrics_jitter defensive pattern).
    from app.services import opd_session_service, teleconsult_slot_service

    try:
        async with AsyncSessionLocal() as db:
            created = await opd_session_service.materialise_all(db)
        # Teleconsult slots are materialised from the same availability rules
        # (M19.9 schedule fix) — keep the bookable Teleconsult horizon rolling
        # forward + aligned to the declared windows/durations.
        async with AsyncSessionLocal() as db:
            tele_created, tele_removed = await teleconsult_slot_service.materialise_all_teleconsult(db)
        log.info(
            "opd_materialiser_run",
            created=created, tele_created=tele_created, tele_removed=tele_removed,
        )
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("opd_materialiser_failed", error=str(exc))


def register_opd_materialiser(scheduler: AsyncIOScheduler) -> None:
    """Add the daily OPD-session materialisation job to ``scheduler``.

    Runs at 02:00 server time daily, plus once immediately at startup so
    a freshly-booted instance has the full forward window.
    """
    scheduler.add_job(
        _materialise,
        "cron",
        hour=2,
        minute=0,
        id="opd_materialiser",
        next_run_time=datetime.now(timezone.utc),  # also run once now
        replace_existing=True,
    )
    log.info("opd_materialiser_registered")
