"""Aria-on-WhatsApp Phase 6 — background outbound dispatch worker.

Registers a recurring APScheduler job that drains the WhatsApp outbound queue
(``whatsapp_outbound_queue``) and sends each due row via Meta, with retry +
backoff. See ``app/services/whatsapp_dispatch_service.py`` for the queue/worker
logic — this module only owns the scheduling wrapper, mirroring
``tasks.whatsapp_reminders`` / ``tasks.whatsapp_outbound``.

Wired from ``main.py``'s lifespan via :func:`register_whatsapp_dispatch`. The
interval is short (``WHATSAPP_DISPATCH_INTERVAL_SECONDS``) so an enqueued
report-ready / appointment-confirmation send goes out within seconds, while the
triggering request returned immediately.
"""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import settings
from app.database import AsyncSessionLocal

log = structlog.get_logger()


async def _run_dispatch() -> None:
    from app.services import whatsapp_dispatch_service

    try:
        async with AsyncSessionLocal() as db:
            await whatsapp_dispatch_service.process_queue(db)
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("whatsapp_dispatch_worker_failed", error=str(exc))


def register_whatsapp_dispatch(scheduler: AsyncIOScheduler) -> None:
    """Add the WhatsApp outbound-queue dispatch worker to ``scheduler``."""
    scheduler.add_job(
        _run_dispatch,
        "interval",
        seconds=settings.WHATSAPP_DISPATCH_INTERVAL_SECONDS,
        id="whatsapp_outbound_dispatch",
        replace_existing=True,
        max_instances=1,  # never run two drains concurrently against one queue
    )
    log.info("whatsapp_outbound_dispatch_registered")
