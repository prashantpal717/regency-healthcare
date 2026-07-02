"""Aria-on-WhatsApp Phase 6 — WhatsApp message-log retention purge job.

Registers a recurring APScheduler job that hard-deletes ``whatsapp_messages``
rows past the DPDP retention horizon. See
``app/services/whatsapp_retention_service.py`` for the purge logic and the
minimised audit trail that survives it — this module only owns the scheduling
wrapper, mirroring ``tasks.whatsapp_reminders`` / ``tasks.whatsapp_outbound``.

Wired from ``main.py``'s lifespan via :func:`register_whatsapp_retention`. The
cadence is daily-ish (``WHATSAPP_RETENTION_SWEEP_INTERVAL_HOURS``) — retention
is a horizon measured in days, so an exact run time does not matter.
"""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import settings
from app.database import AsyncSessionLocal

log = structlog.get_logger()


async def _run_purge() -> None:
    from app.services import whatsapp_retention_service

    try:
        async with AsyncSessionLocal() as db:
            count = await whatsapp_retention_service.purge_expired_messages(db)
        if count:
            log.info("whatsapp_retention_purge_run", purged=count)
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("whatsapp_retention_purge_failed", error=str(exc))


def register_whatsapp_retention(scheduler: AsyncIOScheduler) -> None:
    """Add the WhatsApp message-log retention purge job to ``scheduler``."""
    scheduler.add_job(
        _run_purge,
        "interval",
        hours=settings.WHATSAPP_RETENTION_SWEEP_INTERVAL_HOURS,
        id="whatsapp_retention_purge",
        replace_existing=True,
    )
    log.info("whatsapp_retention_purge_registered")
