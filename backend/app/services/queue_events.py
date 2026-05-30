"""In-process pub/sub broker for OPD queue events (M19.9 Phase 2D).

Powers the live patient tracker (`/portal/appointments/[id]`). When the
doctor works the queue (P2C), the orchestrator publishes small events
here; the SSE endpoint (`GET /api/sessions/{id}/stream`) subscribes and
fans them out to every connected patient page for that session.

Why in-process?
---------------
The design (`docs/dual-mode-scheduling-design.md` §5/§9) caps concurrent
subscribers per session at `max_capacity` (~50). A single-worker
in-process fan-out is plenty at that scale, and the project's Redis
fallback (`app.redis_client._MemoryRedis`) has no pub/sub anyway. The
broker is deliberately tiny and self-contained so a Redis-backed
implementation (real pub/sub across workers) can replace it without
touching call sites — they only use :func:`publish` / :func:`subscribe`.

Events (JSON dicts, ``type`` discriminates)::

    {"type": "session_started",  "session_id", "at"}
    {"type": "token_called",     "calling_token", "called_at"}
    {"type": "token_completed",  "completed_token", "duration_minutes", "new_avg"}
    {"type": "token_skipped",    "skipped_token"}
    {"type": "eta_recomputed",   "token_number", "estimated_visit_time"}
    {"type": "session_ended",    "session_id", "at"}

``eta_recomputed`` fires once per still-waiting token on every queue
transition, so a tracker can update its own ETA by matching
``token_number``.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import AsyncIterator

import structlog

log = structlog.get_logger()

# session_id (str) → set of per-subscriber queues.
_subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
# Bound each subscriber queue so a stalled client can't grow memory without
# limit — overflow events are dropped for that slow subscriber only.
_MAX_QUEUED = 100


async def publish(session_id: str, event: dict) -> None:
    """Fan an event out to every current subscriber of a session.

    Non-blocking and best-effort: a subscriber whose queue is full (a
    stalled/slow client) simply drops the event rather than back-pressuring
    the doctor's request. Unknown sessions (no subscribers) are a no-op.
    """
    queues = _subscribers.get(session_id)
    if not queues:
        return
    for q in list(queues):
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            log.warning("queue_events_subscriber_overflow", session_id=session_id)


async def publish_many(session_id: str, events: list[dict]) -> None:
    """Publish a batch of events in order (e.g. one eta_recomputed per token)."""
    for ev in events:
        await publish(session_id, ev)


async def subscribe(session_id: str) -> AsyncIterator[dict]:
    """Async generator yielding events for a session until the caller stops.

    Registers a fresh bounded queue, yields events as they arrive, and
    always unregisters on exit (client disconnect / cancellation), tidying
    the session entry once its last subscriber leaves.
    """
    q: asyncio.Queue = asyncio.Queue(maxsize=_MAX_QUEUED)
    _subscribers[session_id].add(q)
    log.info("queue_events_subscribed", session_id=session_id,
             subscribers=len(_subscribers[session_id]))
    try:
        while True:
            yield await q.get()
    finally:
        subs = _subscribers.get(session_id)
        if subs is not None:
            subs.discard(q)
            if not subs:
                _subscribers.pop(session_id, None)
        log.info("queue_events_unsubscribed", session_id=session_id)


def subscriber_count(session_id: str) -> int:
    """Number of live subscribers for a session (diagnostics / tests)."""
    return len(_subscribers.get(session_id, ()))
