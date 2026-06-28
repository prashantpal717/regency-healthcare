"""Aria-on-WhatsApp Phase 3 — no-show prevention reminder sweep.

Registers a recurring APScheduler job (every 15 minutes) that drives the
T-2h send / T-30m nudge / T-15m escalate cycle for upcoming OPD and
teleconsult appointments. See ``app/services/whatsapp_noshow_service.py``
for the actual eligibility, idempotency, and classification logic — this
module only owns the scheduling wrapper.

Wired from ``main.py``'s lifespan via :func:`register_whatsapp_reminders`.
A 15-minute cadence keeps each lead-time window (120/30/15 minutes) from
slipping more than one tick, while staying cheap when there is nothing to
do — the service's own candidate query is the filter, not this job.
"""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.database import AsyncSessionLocal

log = structlog.get_logger()

_INTERVAL_MINUTES = 15


async def _run_sweep() -> None:
    from app.services import whatsapp_noshow_service

    try:
        async with AsyncSessionLocal() as db:
            counts = await whatsapp_noshow_service.run_reminder_sweep(db)
        if any(counts.values()):
            log.info("whatsapp_noshow_sweep_run", **counts)
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("whatsapp_noshow_sweep_failed", error=str(exc))


def register_whatsapp_reminders(scheduler: AsyncIOScheduler) -> None:
    """Add the 15-minute no-show reminder sweep job to ``scheduler``."""
    scheduler.add_job(
        _run_sweep,
        "interval",
        minutes=_INTERVAL_MINUTES,
        id="whatsapp_noshow_reminders",
        replace_existing=True,
    )
    log.info("whatsapp_noshow_reminders_registered")
