"""WhatsApp analytics sweeper (Aria-on-WhatsApp Phase 7).

Registers an interval job on the shared scheduler that runs the full analytics
pass: stitch unassigned messages into conversations, close conversations whose
Meta window lapsed, analyse anything still ``pending``, and refresh contact
rollups (:func:`whatsapp_analytics_service.process_pending`).

Why a sweeper *and* immediate analysis?
    The webhook fires :func:`whatsapp_analytics_service.schedule_ingest` for
    near-real-time dashboard updates. This periodic job is the safety net: it
    catches messages whose immediate task failed, or that arrived while the
    process was restarting, and it is the *only* thing that closes an idle
    conversation — a contact who simply stops replying generates no further
    webhook traffic, so nothing else would ever notice the window lapsing.

Defensive like every other task here: a slow/broken service import or a
per-batch error never crashes the scheduler loop.
"""

from __future__ import annotations

from datetime import datetime, timezone

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import settings
from app.database import AsyncSessionLocal

log = structlog.get_logger()


async def _drain() -> None:
    from app.redis_client import get_redis_client
    from app.services import whatsapp_analytics_service

    try:
        redis = get_redis_client()
        async with AsyncSessionLocal() as db:
            result = await whatsapp_analytics_service.process_pending(db, redis)
        if any(result.values()):
            log.info("whatsapp_analytics_drain_run", **result)
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("whatsapp_analytics_drain_failed", error=str(exc))


def register_whatsapp_analytics(scheduler: AsyncIOScheduler) -> None:
    """Add the periodic WhatsApp analytics pass to ``scheduler``.

    Interval is ``settings.WHATSAPP_ANALYTICS_INTERVAL_SECONDS`` (also runs once
    at startup so a fresh boot clears any backlog — including the very first
    boot after the Phase 7 migration, when every historical message is
    unassigned). No-op when ``settings.WHATSAPP_ANALYTICS_ENABLED`` is false.
    """
    if not settings.WHATSAPP_ANALYTICS_ENABLED:
        log.info("whatsapp_analytics_disabled")
        return
    scheduler.add_job(
        _drain,
        "interval",
        seconds=settings.WHATSAPP_ANALYTICS_INTERVAL_SECONDS,
        id="whatsapp_analytics_drain",
        next_run_time=datetime.now(timezone.utc),  # also run once now
        replace_existing=True,
        max_instances=1,  # never overlap passes — the stitcher is order-sensitive
    )
    log.info(
        "whatsapp_analytics_registered",
        interval=settings.WHATSAPP_ANALYTICS_INTERVAL_SECONDS,
    )
