"""Post-call analytics sweeper (Aria-Voice Phase 3).

Registers an interval job onto the shared scheduler that drains any
``voice_call_analytics`` rows still ``pending`` and runs the offline-first
post-call pipeline on them (:func:`voice_analytics_service.process_pending`).

Why a sweeper *and* immediate analysis?
    ``record_call_end`` kicks off immediate fire-and-forget analysis for
    near-real-time dashboard updates. This periodic job is the safety net: it
    catches calls whose immediate task failed, or that ended while the process
    was restarting — guaranteeing every call is eventually analysed
    (offline-first completeness).

Defensive like the other tasks: a slow/broken service import or a per-batch
error never crashes the scheduler loop.
"""

from __future__ import annotations

from datetime import datetime, timezone

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import settings
from app.database import AsyncSessionLocal

log = structlog.get_logger()


async def _drain() -> None:
    from app.services import voice_analytics_service

    try:
        async with AsyncSessionLocal() as db:
            processed = await voice_analytics_service.process_pending(db)
        if processed:
            log.info("voice_analytics_drain_run", processed=processed)
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("voice_analytics_drain_failed", error=str(exc))


def register_voice_analytics(scheduler: AsyncIOScheduler) -> None:
    """Add the periodic post-call analytics drain to ``scheduler``.

    Interval is ``settings.VOICE_ANALYTICS_INTERVAL_SECONDS`` (also runs once at
    startup so a fresh boot clears any backlog). No-op when
    ``settings.VOICE_ANALYTICS_ENABLED`` is false.
    """
    if not settings.VOICE_ANALYTICS_ENABLED:
        log.info("voice_analytics_disabled")
        return
    scheduler.add_job(
        _drain,
        "interval",
        seconds=settings.VOICE_ANALYTICS_INTERVAL_SECONDS,
        id="voice_analytics_drain",
        next_run_time=datetime.now(timezone.utc),  # also run once now
        replace_existing=True,
        max_instances=1,  # never overlap drains
    )
    log.info("voice_analytics_registered", interval=settings.VOICE_ANALYTICS_INTERVAL_SECONDS)
