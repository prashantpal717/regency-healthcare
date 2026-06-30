"""Aria-on-WhatsApp Phase 5 — sweep-driven outbound reminder job.

Registers a recurring APScheduler job that drives the billing / refill /
pharmacy-ready reminder sweep. See
``app/services/whatsapp_outbound_sweep_service.py`` for the eligibility,
backfill-guard, and idempotency logic — this module only owns the scheduling
wrapper, mirroring ``tasks.whatsapp_reminders``.

Wired from ``main.py``'s lifespan via :func:`register_whatsapp_outbound`. The
cadence (``WHATSAPP_OUTBOUND_SWEEP_INTERVAL_MINUTES``) is generous because
none of these reminders is time-critical to the minute — the recency lookback
windows are far wider than the tick.
"""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import settings
from app.database import AsyncSessionLocal

log = structlog.get_logger()


async def _run_sweep() -> None:
    from app.services import whatsapp_outbound_sweep_service

    try:
        async with AsyncSessionLocal() as db:
            counts = await whatsapp_outbound_sweep_service.run_outbound_sweep(db)
        if any(counts.values()):
            log.info("whatsapp_outbound_sweep_run", **counts)
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("whatsapp_outbound_sweep_failed", error=str(exc))


def register_whatsapp_outbound(scheduler: AsyncIOScheduler) -> None:
    """Add the billing/refill/pharmacy-ready reminder sweep job to ``scheduler``."""
    scheduler.add_job(
        _run_sweep,
        "interval",
        minutes=settings.WHATSAPP_OUTBOUND_SWEEP_INTERVAL_MINUTES,
        id="whatsapp_outbound_reminders",
        replace_existing=True,
    )
    log.info("whatsapp_outbound_reminders_registered")
