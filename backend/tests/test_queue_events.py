"""Tests for the in-process OPD queue-events pub/sub broker (M19.9 Phase 2D).

Pure in-process, no DB — covers publish/subscribe fan-out, the bounded-
queue overflow guard, publish_many ordering, and subscriber cleanup on
unsubscribe.
"""

from __future__ import annotations

import asyncio

import pytest

from app.services import queue_events


@pytest.mark.asyncio
async def test_publish_to_unknown_session_is_a_noop():
    await queue_events.publish("no-such-session", {"type": "token_called"})
    assert queue_events.subscriber_count("no-such-session") == 0


@pytest.mark.asyncio
async def test_subscribe_receives_published_events_and_unsubscribes_on_exit():
    session_id = "sess-1"
    gen = queue_events.subscribe(session_id)
    first = asyncio.create_task(gen.__anext__())
    await asyncio.sleep(0)  # let the generator register its queue
    assert queue_events.subscriber_count(session_id) == 1

    await queue_events.publish(session_id, {"type": "session_started"})
    event = await first
    assert event == {"type": "session_started"}

    await gen.aclose()
    assert queue_events.subscriber_count(session_id) == 0


@pytest.mark.asyncio
async def test_publish_many_delivers_events_in_order():
    session_id = "sess-2"
    gen = queue_events.subscribe(session_id)
    task = asyncio.create_task(gen.__anext__())
    await asyncio.sleep(0)

    events = [
        {"type": "eta_recomputed", "token_number": 1},
        {"type": "eta_recomputed", "token_number": 2},
    ]
    await queue_events.publish_many(session_id, events)

    received = [await task]
    received.append(await gen.__anext__())
    assert received == events
    await gen.aclose()


@pytest.mark.asyncio
async def test_full_queue_drops_event_for_slow_subscriber(monkeypatch):
    session_id = "sess-3"
    monkeypatch.setattr(queue_events, "_MAX_QUEUED", 1)
    gen = queue_events.subscribe(session_id)
    task = asyncio.create_task(gen.__anext__())
    await asyncio.sleep(0)

    # First publish fills the bounded queue (size 1); the caller never
    # drains it, so the second publish must overflow silently.
    await queue_events.publish(session_id, {"type": "a"})
    await queue_events.publish(session_id, {"type": "b"})  # dropped, not raised

    first = await task
    assert first == {"type": "a"}
    await gen.aclose()
