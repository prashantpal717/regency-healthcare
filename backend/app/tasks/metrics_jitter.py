"""Background metric jitter — simulates real-time dashboard fluctuation.

Runs an APScheduler ``AsyncIOScheduler`` that fires every 30 seconds to
add small noise to ``OperationsMetric.value_current`` and
``DepartmentLoad.load_percent``, mean-reverting toward each row's
first-observed value.  This makes the operations dashboard look "live"
in demo / dev without requiring an external data feed.

The noise is anchored (not compounded on the previous tick's value) —
an earlier version applied ``value * (1 ± pct)`` repeatedly, which is a
proportional random walk that decays toward zero over many iterations
even though each individual step is unbiased (Jensen's inequality).
Anchoring to a fixed baseline with mean reversion keeps values
oscillating in a bounded band instead.

Lifecycle
---------
``start_scheduler()`` is called during the FastAPI lifespan (see
``main.py``).  ``stop_scheduler()`` is called on shutdown.

Production note: in a real deployment this job would be replaced by an
ingestion pipeline or a CDC stream from the hospital information system.
"""

from __future__ import annotations

import random
from uuid import UUID

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models.operations_metric import DepartmentLoad, OperationsMetric

log = structlog.get_logger()

_scheduler: AsyncIOScheduler | None = None

# First-observed value per row, used as the reversion anchor so jitter
# oscillates around a stable baseline instead of compounding drift.
_metric_baselines: dict[UUID, float] = {}
_load_baselines: dict[int, float] = {}

_REVERSION = 0.3  # fraction pulled back toward baseline each tick


def _jitter(baseline: float, value: float, pct: float) -> float:
    reverted = value + (baseline - value) * _REVERSION
    delta = baseline * pct
    return max(0.0, reverted + random.uniform(-delta, delta))


async def _jitter_metrics() -> None:
    try:
        async with AsyncSessionLocal() as db:
            metrics = list((await db.execute(select(OperationsMetric))).scalars().all())
            for m in metrics:
                baseline = _metric_baselines.setdefault(m.id, float(m.value_current))
                m.value_current = _jitter(baseline, float(m.value_current), 0.05)
                if m.value_total is not None:
                    m.value_current = min(m.value_current, float(m.value_total))

            loads = list((await db.execute(select(DepartmentLoad))).scalars().all())
            for dl in loads:
                baseline = _load_baselines.setdefault(dl.id, float(dl.load_percent))
                dl.load_percent = min(
                    100, max(0, int(_jitter(baseline, dl.load_percent, 0.10)))
                )

            await db.commit()
    except Exception as exc:
        log.warning("metrics_jitter_failed", error=str(exc))


def start_scheduler() -> AsyncIOScheduler:
    global _scheduler
    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(_jitter_metrics, "interval", seconds=30, id="metrics_jitter")
    _scheduler.start()
    log.info("scheduler_started")
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        log.info("scheduler_stopped")
