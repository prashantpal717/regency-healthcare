"""OPD queue keepalive recompute — periodic ETA tick (M19.9 Phase 2D).

Registers a recurring APScheduler job (every 5 minutes) that re-anchors
the waiting-token ETAs of any ACTIVE OPD session whose doctor has gone
quiet, so a late-running queue's live trackers don't show ETAs stuck in
the past. See ``doctor_queue_service.keepalive_recompute_active``.

Wired from ``main.py``'s lifespan via :func:`register_queue_keepalive`.
On-time sessions are skipped, so this is cheap and silent until a doctor
actually falls behind.
"""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.database import AsyncSessionLocal

log = structlog.get_logger()

_INTERVAL_MINUTES = 5


async def _keepalive() -> None:
    from app.services import doctor_queue_service

    try:
        async with AsyncSessionLocal() as db:
            touched = await doctor_queue_service.keepalive_recompute_active(db)
        if touched:
            log.info("queue_keepalive_run", sessions_shifted=touched)
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("queue_keepalive_failed", error=str(exc))


def register_queue_keepalive(scheduler: AsyncIOScheduler) -> None:
    """Add the 5-minute OPD queue keepalive recompute job to ``scheduler``."""
    scheduler.add_job(
        _keepalive,
        "interval",
        minutes=_INTERVAL_MINUTES,
        id="queue_keepalive",
        replace_existing=True,
    )
    log.info("queue_keepalive_registered")
