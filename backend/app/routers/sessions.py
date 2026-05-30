"""OPD session live stream (M19.9 Phase 2D).

Exposes the SSE endpoint the patient tracker page subscribes to:

    GET /api/sessions/{session_id}/stream  →  text/event-stream

It fans out the queue events the doctor's orchestrator publishes (P2C)
via the in-process broker (:mod:`app.services.queue_events`). Events carry
only token numbers + times + averages — **no PII** — so the stream needs
no auth and the browser's native ``EventSource`` can consume it directly.

Framing
-------
Standard SSE: each event is ``data: {json}\\n\\n``. A ``: keepalive``
comment is sent every ``_KEEPALIVE_SECONDS`` so proxies/load-balancers
don't drop an idle connection (the doctor may not click anything for
minutes). On client disconnect the generator is cancelled and the broker
subscription is cleaned up in :func:`queue_events.subscribe`'s ``finally``.
"""

from __future__ import annotations

import asyncio
import json

import structlog
from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.services import queue_events

router = APIRouter(prefix="/api/sessions", tags=["sessions"])
log = structlog.get_logger()

_KEEPALIVE_SECONDS = 20


@router.get("/{session_id}/stream")
async def stream_session(session_id: str) -> StreamingResponse:
    """SSE stream of live queue events for one OPD session."""

    async def event_gen():
        # Tell the client we're connected (also flushes headers promptly).
        yield ": connected\n\n"
        subscription = queue_events.subscribe(session_id)
        try:
            while True:
                try:
                    event = await asyncio.wait_for(
                        subscription.__anext__(), timeout=_KEEPALIVE_SECONDS
                    )
                except asyncio.TimeoutError:
                    # No events for a while — keep the connection warm.
                    yield ": keepalive\n\n"
                    continue
                yield f"data: {json.dumps(event)}\n\n"
        except asyncio.CancelledError:
            # Client disconnected — let the subscription's finally clean up.
            raise
        finally:
            await subscription.aclose()

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
