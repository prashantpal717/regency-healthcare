"""Coverage for the thin APScheduler wrapper modules under app/tasks/.

Each of these modules is a `_job()` (delegates to an already-tested
service function, wrapped in try/except so a failure never crashes the
scheduler loop) plus a `register_X(scheduler)` that adds it as a job.
These tests exercise both halves against an empty/trivial DB state —
the underlying service logic itself is covered by that service's own
test file; this file only closes the gap on the scheduling wrapper.
"""

from __future__ import annotations

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import settings
from app.tasks.leave_accrual import _accrue, register_leave_accrual
from app.tasks.metrics_jitter import (
    _jitter,
    _jitter_metrics,
    start_scheduler,
    stop_scheduler,
)
from app.tasks.opd_materialiser import _materialise, register_opd_materialiser
from app.tasks.queue_keepalive import _keepalive, register_queue_keepalive
from app.tasks.voice_analytics_drain import _drain, register_voice_analytics
from app.tasks.whatsapp_dispatch import _run_dispatch, register_whatsapp_dispatch
from app.tasks.whatsapp_outbound import _run_sweep as _run_outbound_sweep
from app.tasks.whatsapp_outbound import register_whatsapp_outbound
from app.tasks.whatsapp_reminders import _run_sweep as _run_noshow_sweep
from app.tasks.whatsapp_reminders import register_whatsapp_reminders
from app.tasks.whatsapp_retention import _run_purge, register_whatsapp_retention


def _fresh_scheduler() -> AsyncIOScheduler:
    return AsyncIOScheduler()


async def test_leave_accrual_job_and_registration(db):
    await _accrue()  # empty DB — no employees/leave types, exercises the no-op path

    sched = _fresh_scheduler()
    register_leave_accrual(sched)
    job = sched.get_job("leave_accrual")
    assert job is not None
    assert job.trigger.__class__.__name__ == "CronTrigger"


async def test_metrics_jitter_helpers_and_scheduler_lifecycle(db):
    # ``_jitter`` mean-reverts a value toward a baseline (rather than
    # compounding noise on itself forever, which decays toward zero over
    # many ticks) — baseline == value here just smoke-tests the call shape.
    assert _jitter(100.0, 100.0, 0.05) >= 0.0
    await _jitter_metrics()  # empty DB — no OperationsMetric/DepartmentLoad rows

    sched = start_scheduler()
    try:
        assert sched.get_job("metrics_jitter") is not None
    finally:
        stop_scheduler()


async def test_opd_materialiser_job_and_registration(db):
    await _materialise()  # empty DB — no doctors/availability, exercises the no-op path

    sched = _fresh_scheduler()
    register_opd_materialiser(sched)
    assert sched.get_job("opd_materialiser") is not None


async def test_queue_keepalive_job_and_registration(db):
    await _keepalive()  # empty DB — no ACTIVE sessions

    sched = _fresh_scheduler()
    register_queue_keepalive(sched)
    job = sched.get_job("queue_keepalive")
    assert job is not None
    assert job.trigger.__class__.__name__ == "IntervalTrigger"


async def test_voice_analytics_drain_job_and_registration(db, monkeypatch):
    await _drain()  # empty DB — nothing pending

    sched = _fresh_scheduler()
    register_voice_analytics(sched)
    assert sched.get_job("voice_analytics_drain") is not None

    # Disabled branch — must no-op rather than register.
    monkeypatch.setattr(settings, "VOICE_ANALYTICS_ENABLED", False, raising=False)
    sched2 = _fresh_scheduler()
    register_voice_analytics(sched2)
    assert sched2.get_job("voice_analytics_drain") is None


async def test_whatsapp_dispatch_job_and_registration(db):
    await _run_dispatch()  # empty DB — no queued messages

    sched = _fresh_scheduler()
    register_whatsapp_dispatch(sched)
    assert sched.get_job("whatsapp_outbound_dispatch") is not None


async def test_whatsapp_outbound_sweep_job_and_registration(db):
    await _run_outbound_sweep()  # empty DB — nothing eligible

    sched = _fresh_scheduler()
    register_whatsapp_outbound(sched)
    assert sched.get_job("whatsapp_outbound_reminders") is not None


async def test_whatsapp_noshow_sweep_job_and_registration(db):
    await _run_noshow_sweep()  # empty DB — no upcoming appointments

    sched = _fresh_scheduler()
    register_whatsapp_reminders(sched)
    assert sched.get_job("whatsapp_noshow_reminders") is not None


async def test_whatsapp_retention_purge_job_and_registration(db):
    await _run_purge()  # empty DB — nothing past the retention horizon

    sched = _fresh_scheduler()
    register_whatsapp_retention(sched)
    assert sched.get_job("whatsapp_retention_purge") is not None
