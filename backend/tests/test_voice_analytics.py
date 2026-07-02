"""Tests for the Aria-Voice post-call analytics pipeline (Phase 3).

Exercises the deterministic rule-based path (no model configured), which is the
offline-first default. The immediate fire-and-forget analysis kicked off by
``record_call_end`` is stubbed out so each test drives ``analyze_call`` /
``process_pending`` explicitly and stays deterministic.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.config import settings
from app.dependencies import settings as dep_settings
from app.models.voice_call import VoiceCall, VoiceCallAnalytics
from app.services import voice_analytics_service

_SECRET = "test_ingest_secret_value"


@pytest.fixture(autouse=True)
def _setup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dep_settings, "VOICE_INGEST_SECRET", _SECRET, raising=False)
    monkeypatch.setattr(settings, "VOICE_ANALYTICS_MODEL", "", raising=False)  # rules only
    # Make call-end's immediate analysis a no-op so tests are deterministic.
    monkeypatch.setattr(voice_analytics_service, "schedule_analysis", lambda *a, **k: None)


def _ing() -> dict[str, str]:
    return {"X-Voice-Ingest-Secret": _SECRET}


async def _make_call(client, sid, caller_turns, *, caller_number=None, status="completed"):
    await client.post(
        "/api/voice/calls/start",
        headers=_ing(),
        json={"call_sid": sid, "caller_number": caller_number, "language": "hi"},
    )
    for txt in caller_turns:
        await client.post(f"/api/voice/calls/{sid}/turn", headers=_ing(), json={"role": "caller", "text": txt})
        await client.post(f"/api/voice/calls/{sid}/turn", headers=_ing(), json={"role": "agent", "text": "ठीक है"})
    await client.post(f"/api/voice/calls/{sid}/end", headers=_ing(), json={"status": status, "duration_seconds": 30})


async def _call_id(db, sid):
    return (await db.execute(select(VoiceCall).where(VoiceCall.call_sid == sid))).scalar_one().id


async def test_rule_based_doctor_call(client, db) -> None:
    sid = "AN_" + uuid.uuid4().hex[:8]
    await _make_call(client, sid, ["Kanpur में cardiologist doctor चाहिए, thank you"])
    row = await voice_analytics_service.analyze_call(db, await _call_id(db, sid))

    assert row is not None
    assert row.processing_status == "done"
    assert row.provider == "rules"
    assert row.intent in ("doctor_availability", "appointment")
    assert row.entities.get("specialty") == "cardiology"
    assert row.entities.get("city") == "Kanpur"
    assert row.resolution == "resolved"
    assert row.sentiment == "positive"  # "thank you" present
    assert row.summary


async def test_emergency_escalates_and_flags(client, db) -> None:
    sid = "AN_" + uuid.uuid4().hex[:8]
    await _make_call(client, sid, ["सीने में दर्द हो रहा है, ambulance भेजो"])
    cid = await _call_id(db, sid)
    row = await voice_analytics_service.analyze_call(db, cid)

    assert row.intent == "emergency"
    assert row.resolution == "escalated"
    assert "out_of_scope" in row.flags
    assert "patient_distress" in row.flags
    assert row.unresolved_query  # escalated → last caller utterance captured

    # The call's outcome/escalation are reconciled with the analysis.
    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == cid))).scalar_one()
    assert call.outcome == "escalated"
    assert call.escalated is True


async def test_analysis_is_idempotent(client, db) -> None:
    sid = "AN_" + uuid.uuid4().hex[:8]
    await _make_call(client, sid, ["visiting hours क्या हैं?"])
    cid = await _call_id(db, sid)

    r1 = await voice_analytics_service.analyze_call(db, cid)
    r2 = await voice_analytics_service.analyze_call(db, cid)  # must not re-process
    assert r1.id == r2.id
    assert r2.processing_status == "done"
    assert r2.intent == "visiting_hours"


async def test_repeat_caller_flag(client, db) -> None:
    num = "+919812345699"
    s1, s2 = "AN_" + uuid.uuid4().hex[:8], "AN_" + uuid.uuid4().hex[:8]
    await _make_call(client, s1, ["hello"], caller_number=num)
    await _make_call(client, s2, ["doctor चाहिए"], caller_number=num)

    row = await voice_analytics_service.analyze_call(db, await _call_id(db, s2))
    assert "repeat_caller" in row.flags


async def test_process_pending_drains(client, db) -> None:
    sid = "AN_" + uuid.uuid4().hex[:8]
    await _make_call(client, sid, ["insurance और billing के बारे में बताइए"])

    n = await voice_analytics_service.process_pending(db)
    assert n >= 1

    row = (
        await db.execute(
            select(VoiceCallAnalytics).join(VoiceCall, VoiceCallAnalytics.call_id == VoiceCall.id)
            .where(VoiceCall.call_sid == sid)
        )
    ).scalar_one()
    assert row.processing_status == "done"
    assert row.intent == "billing_insurance"
