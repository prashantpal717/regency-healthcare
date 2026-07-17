"""Feedback invitation lifecycle sweep (feedback ecosystem Phase 0).

Registers a recurring APScheduler job (every 30 minutes) that advances
invitation lifecycles via ``feedback_service.run_lifecycle_sweep``:
``issued → reminded`` once ``remind_at`` passes, and ``issued | reminded
→ expired`` once ``expires_at`` passes. The service owns the transition
logic — this module only owns the scheduling wrapper, mirroring the other
``app/tasks`` jobs.

Wired from ``main.py``'s lifespan via :func:`register_feedback_lifecycle`.
A 30-minute cadence is plenty: remind/expiry windows are measured in days,
and the token endpoints expire stale invitations eagerly on access, so the
sweep is a janitor, not a gate.

Idempotency: the sweep only moves rows whose deadline has passed and never
moves a row twice — safe to re-run at any frequency.

Failure behaviour: exceptions are logged and swallowed; APScheduler keeps
the schedule and the app keeps running.
"""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.database import AsyncSessionLocal

log = structlog.get_logger()

_INTERVAL_MINUTES = 30


async def _run_sweep() -> None:
    from app.services import feedback_service

    try:
        async with AsyncSessionLocal() as db:
            counts = await feedback_service.run_lifecycle_sweep(db)
        if any(counts.values()):
            log.info("feedback_lifecycle_sweep_run", **counts)
    except Exception as exc:  # noqa: BLE001 — never let a job crash the loop
        log.warning("feedback_lifecycle_sweep_failed", error=str(exc))

    # Phase 3 — employee cycles (scorecard edges + pulse rules). Gated by
    # per-edge/per-rule cadence stamps, so a 30-min tick issues at most one
    # cycle per cadence window; failures never block the lifecycle pass.
    try:
        async with AsyncSessionLocal() as db:
            counts = await feedback_service.run_cycle_sweep(db)
        if any(counts.values()):
            log.info("feedback_cycle_sweep_run", **counts)
    except Exception as exc:  # noqa: BLE001
        log.warning("feedback_cycle_sweep_failed", error=str(exc))

    # Phase 5 — implicit-signal ingestion (grievances + negative voice
    # sentiment → feedback_signals). Idempotent via per-row refs.
    from app.services import feedback_xm_service

    try:
        async with AsyncSessionLocal() as db:
            counts = await feedback_xm_service.ingest_implicit_signals(db)
        if any(counts.values()):
            log.info("feedback_implicit_sweep_run", **counts)
    except Exception as exc:  # noqa: BLE001
        log.warning("feedback_implicit_sweep_failed", error=str(exc))


def register_feedback_lifecycle(scheduler: AsyncIOScheduler) -> None:
    """Add the 30-minute invitation lifecycle sweep to ``scheduler``."""
    scheduler.add_job(
        _run_sweep,
        "interval",
        minutes=_INTERVAL_MINUTES,
        id="feedback_lifecycle_sweep",
        replace_existing=True,
    )
    log.info("feedback_lifecycle_registered")
