"""Background metric jitter — simulates real-time dashboard fluctuation.

Runs an APScheduler ``AsyncIOScheduler`` that fires every 30 seconds to
add ±5 % noise to ``OperationsMetric.value_current`` and ±10 % to
``DepartmentLoad.load_percent``.  This makes the operations dashboard
look "live" in demo / dev without requiring an external data feed.

Lifecycle
---------
``start_scheduler()`` is called during the FastAPI lifespan (see
``main.py``).  ``stop_scheduler()`` is called on shutdown.

Production note: in a real deployment this job would be replaced by an
ingestion pipeline or a CDC stream from the hospital information system.
"""

from __future__ import annotations

import random

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models.operations_metric import DepartmentLoad, OperationsMetric

log = structlog.get_logger()

_scheduler: AsyncIOScheduler | None = None


def _jitter(value: float, pct: float = 0.05) -> float:
    delta = value * pct
    return max(0.0, value + random.uniform(-delta, delta))


async def _jitter_metrics() -> None:
    try:
        async with AsyncSessionLocal() as db:
            metrics = list((await db.execute(select(OperationsMetric))).scalars().all())
            for m in metrics:
                m.value_current = _jitter(float(m.value_current))
                if m.value_total is not None:
                    m.value_current = min(m.value_current, float(m.value_total))

            loads = list((await db.execute(select(DepartmentLoad))).scalars().all())
            for dl in loads:
                dl.load_percent = min(100, max(0, int(_jitter(dl.load_percent, 0.10))))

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
