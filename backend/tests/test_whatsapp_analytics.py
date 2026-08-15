"""Tests for the Aria-on-WhatsApp analytics pipeline (Phase 7).

Covers the four things that would silently produce a wrong dashboard:

  - **Conversation boundaries.** Messages inside Meta's 24h window group into
    one conversation; a longer gap starts a new one. This is the grain every
    other number is computed over, so an off-by-one here corrupts everything.
  - **Idempotency.** The immediate task and the periodic sweeper both call the
    same stitcher, so a second pass must be a no-op rather than double-counting.
  - **Sentiment separation.** Clinical distress ("I'm in a lot of pain") must
    NOT register as frustration — otherwise the front desk is paged for every
    unwell patient and learns to ignore the alert.
  - **Hot-path isolation.** Turn telemetry captured in Redis must survive into
    the analytics row, and its absence must never break stitching.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.whatsapp_analytics import (
    WhatsAppAnalyticsStatus,
    WhatsAppContactProfile,
    WhatsAppConversation,
    WhatsAppConversationAnalytics,
    WhatsAppConversationStatus,
    WhatsAppMessageAnalytics,
    WhatsAppSentiment,
)
from app.models.whatsapp_message import WhatsAppMessage
from app.services import conversation_lexicon
from app.services import whatsapp_analytics_service as analytics


def _wa_id() -> str:
    """A distinct contact per test — the schema is shared across the session."""
    return f"9199{uuid.uuid4().int % 10**8:08d}"


async def _msg(
    db: AsyncSession,
    *,
    wa_id: str,
    direction: str = "inbound",
    body: str = "hello",
    minutes_ago: int = 0,
) -> WhatsAppMessage:
    msg = WhatsAppMessage(
        wa_id=wa_id,
        direction=direction,
        message_type="text",
        status="received" if direction == "inbound" else "sent",
        body_text=body,
        meta_message_id=f"wamid.{uuid.uuid4().hex}",
        created_at=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago),
    )
    db.add(msg)
    await db.flush()
    return msg


async def _conversations(db: AsyncSession, wa_id: str) -> list[WhatsAppConversation]:
    return list(
        (
            await db.execute(
                select(WhatsAppConversation)
                .where(WhatsAppConversation.wa_id == wa_id)
                .order_by(WhatsAppConversation.started_at.asc())
            )
        )
        .scalars()
        .all()
    )


# ── Conversation boundaries (Meta's 24h window) ──────────────────────────────


async def test_messages_within_window_form_one_conversation(db: AsyncSession) -> None:
    wa_id = _wa_id()
    await _msg(db, wa_id=wa_id, body="hi", minutes_ago=120)
    await _msg(db, wa_id=wa_id, direction="outbound", body="Hello!", minutes_ago=119)
    await _msg(db, wa_id=wa_id, body="what are OPD timings", minutes_ago=118)

    assert await analytics.stitch_pending_messages(db) == 3

    convs = await _conversations(db, wa_id)
    assert len(convs) == 1
    assert convs[0].message_count == 3
    assert convs[0].inbound_count == 2
    assert convs[0].outbound_count == 1
    # turn_count counts contact turns, not raw messages.
    assert convs[0].turn_count == 2


async def test_gap_beyond_window_starts_new_conversation(db: AsyncSession) -> None:
    wa_id = _wa_id()
    # 3 days ago, then now — well beyond the 24h customer-service window.
    await _msg(db, wa_id=wa_id, body="first question", minutes_ago=60 * 24 * 3)
    await _msg(db, wa_id=wa_id, body="unrelated later question", minutes_ago=1)

    await analytics.stitch_pending_messages(db)

    convs = await _conversations(db, wa_id)
    assert len(convs) == 2
    # The older one is closed with a window_expired reason, not left dangling.
    assert convs[0].status != WhatsAppConversationStatus.active.value
    assert convs[0].end_reason == "window_expired"
    assert convs[1].status == WhatsAppConversationStatus.active.value


async def test_messages_are_sequenced_within_conversation(db: AsyncSession) -> None:
    wa_id = _wa_id()
    await _msg(db, wa_id=wa_id, body="one", minutes_ago=30)
    await _msg(db, wa_id=wa_id, body="two", minutes_ago=20)
    await _msg(db, wa_id=wa_id, body="three", minutes_ago=10)

    await analytics.stitch_pending_messages(db)

    rows = (
        (
            await db.execute(
                select(WhatsAppMessage)
                .where(WhatsAppMessage.wa_id == wa_id)
                .order_by(WhatsAppMessage.seq.asc())
            )
        )
        .scalars()
        .all()
    )
    assert [r.seq for r in rows] == [1, 2, 3]
    assert [r.body_text for r in rows] == ["one", "two", "three"]


# ── Idempotency ──────────────────────────────────────────────────────────────


async def test_second_stitch_pass_is_a_noop(db: AsyncSession) -> None:
    wa_id = _wa_id()
    await _msg(db, wa_id=wa_id, body="hello", minutes_ago=5)

    assert await analytics.stitch_pending_messages(db) == 1
    # The sweeper and the immediate task both run this; the second must find
    # nothing rather than double-counting the same message.
    assert await analytics.stitch_pending_messages(db) == 0

    convs = await _conversations(db, wa_id)
    assert len(convs) == 1
    assert convs[0].message_count == 1


async def test_analyse_conversation_is_idempotent(db: AsyncSession) -> None:
    wa_id = _wa_id()
    await _msg(db, wa_id=wa_id, body="thanks, very helpful", minutes_ago=5)
    await analytics.stitch_pending_messages(db)
    conv = (await _conversations(db, wa_id))[0]

    assert await analytics.analyse_conversation(db, conv.id) is True
    # Already ``done`` → skipped, so a re-analysis cannot re-alert or re-count.
    assert await analytics.analyse_conversation(db, conv.id) is False


# ── Sentiment: the clinical-distress vs. frustration separation ──────────────


async def test_clinical_distress_is_not_scored_as_frustration(db: AsyncSession) -> None:
    """A patient in pain is not a patient angry at us.

    Collapsing these would page the front desk for every unwell contact, which
    trains staff to ignore the alert entirely.
    """
    score = conversation_lexicon.score_text("मुझे बहुत दर्द हो रहा है")
    assert score.is_clinical_distress is True
    assert score.frustration_score == 0.0
    assert score.sentiment != WhatsAppSentiment.frustrated.value


async def test_hinglish_frustration_is_detected(db: AsyncSession) -> None:
    score = conversation_lexicon.score_text("ye bakwas hai, baar baar wahi problem")
    assert score.sentiment == WhatsAppSentiment.frustrated.value
    assert score.frustration_score >= 0.5


async def test_explicit_human_request_flags_escalation(db: AsyncSession) -> None:
    wa_id = _wa_id()
    await _msg(db, wa_id=wa_id, body="I want to talk to someone, not a bot", minutes_ago=5)
    await analytics.stitch_pending_messages(db)

    row = (
        await db.execute(
            select(WhatsAppMessageAnalytics).join(
                WhatsAppMessage, WhatsAppMessage.id == WhatsAppMessageAnalytics.message_id
            ).where(WhatsAppMessage.wa_id == wa_id)
        )
    ).scalar_one()
    assert row.escalation_requested is True


async def test_shouting_counts_toward_frustration(db: AsyncSession) -> None:
    """Typographic anger carries no vocabulary, so no lexicon alone would catch it."""
    assert conversation_lexicon.score_text("THIS IS COMPLETELY UNACCEPTABLE").frustration_score > 0
    assert conversation_lexicon.score_text("where is my report???").frustration_score > 0


async def test_repetition_detection_ignores_short_acknowledgements(db: AsyncSession) -> None:
    # "ok"/"haan" repeat harmlessly and must not read as a struggling contact.
    assert conversation_lexicon.detect_repetition(["ok", "ok", "haan", "haan"]) == 0
    assert (
        conversation_lexicon.detect_repetition(
            ["where is my lab report", "where is my lab report"]
        )
        == 1
    )


# ── Hot-path turn context ────────────────────────────────────────────────────


async def test_turn_context_flows_into_message_analytics(
    db: AsyncSession, fake_redis
) -> None:
    wa_id = _wa_id()
    msg = await _msg(db, wa_id=wa_id, body="what are visiting hours", minutes_ago=5)

    await analytics.record_turn_context(
        fake_redis,
        msg.meta_message_id,
        intent="faq",
        language="en",
        requires_handoff=False,
        llm_latency_ms=850,
        prompt_tokens=120,
        completion_tokens=40,
        provider="anthropic",
        model="claude-sonnet-4-6",
    )
    await analytics.stitch_pending_messages(db, fake_redis)

    row = (
        await db.execute(
            select(WhatsAppMessageAnalytics).where(
                WhatsAppMessageAnalytics.message_id == msg.id
            )
        )
    ).scalar_one()
    assert row.intent == "faq"
    assert row.llm_latency_ms == 850
    assert row.prompt_tokens == 120
    assert row.completion_tokens == 40
    assert row.cost_micro_inr > 0

    conv = (await _conversations(db, wa_id))[0]
    assert conv.language == "en"
    assert conv.prompt_tokens == 120
    assert conv.cost_micro_inr == row.cost_micro_inr


async def test_stitching_works_without_any_turn_context(db: AsyncSession) -> None:
    """Template sends and button taps legitimately have no turn context."""
    wa_id = _wa_id()
    await _msg(db, wa_id=wa_id, direction="outbound", body="Reminder: appointment", minutes_ago=5)

    assert await analytics.stitch_pending_messages(db, redis=None) == 1
    conv = (await _conversations(db, wa_id))[0]
    assert conv.outbound_count == 1
    assert conv.prompt_tokens == 0


async def test_requires_handoff_marks_conversation_escalated(
    db: AsyncSession, fake_redis
) -> None:
    wa_id = _wa_id()
    msg = await _msg(db, wa_id=wa_id, body="I need help urgently", minutes_ago=5)
    await analytics.record_turn_context(
        fake_redis, msg.meta_message_id, intent="emergency", requires_handoff=True
    )
    await analytics.stitch_pending_messages(db, fake_redis)

    conv = (await _conversations(db, wa_id))[0]
    assert conv.escalated is True
    assert conv.escalation_reason == "aria_handoff"


# ── Full pipeline ────────────────────────────────────────────────────────────


async def test_process_pending_runs_end_to_end(db: AsyncSession) -> None:
    wa_id = _wa_id()
    await _msg(db, wa_id=wa_id, body="what are OPD timings", minutes_ago=30)
    await _msg(db, wa_id=wa_id, direction="outbound", body="OPD runs 9am-5pm.", minutes_ago=29)
    await _msg(db, wa_id=wa_id, body="thank you, very helpful", minutes_ago=28)

    result = await analytics.process_pending(db, redis=None)
    assert result["stitched"] == 3
    assert result["analysed"] >= 1

    conv = (await _conversations(db, wa_id))[0]
    row = (
        await db.execute(
            select(WhatsAppConversationAnalytics).where(
                WhatsAppConversationAnalytics.conversation_id == conv.id
            )
        )
    ).scalar_one()
    assert row.processing_status == WhatsAppAnalyticsStatus.done.value
    assert row.overall_sentiment == WhatsAppSentiment.positive.value
    assert row.resolution == "resolved"
    # Trajectory is per-contact-turn, so the bot's reply is not scored.
    assert len(row.sentiment_trajectory) == 2

    profile = (
        await db.execute(
            select(WhatsAppContactProfile).where(WhatsAppContactProfile.wa_id == wa_id)
        )
    ).scalar_one()
    assert profile.conversation_count == 1
    assert profile.message_count == 3


async def test_close_stale_conversations_closes_only_expired(db: AsyncSession) -> None:
    fresh, stale = _wa_id(), _wa_id()
    await _msg(db, wa_id=fresh, body="recent", minutes_ago=10)
    await _msg(db, wa_id=stale, body="old", minutes_ago=60 * 30)  # 30h ago
    await analytics.stitch_pending_messages(db)

    assert await analytics.close_stale_conversations(db) == 1
    assert (await _conversations(db, fresh))[0].status == WhatsAppConversationStatus.active.value

    closed = (await _conversations(db, stale))[0]
    assert closed.status != WhatsAppConversationStatus.active.value
    assert closed.duration_seconds is not None


async def test_turn_context_survives_redis_failure(db: AsyncSession) -> None:
    """A Redis blip must degrade a dashboard number, never the patient's reply."""

    class _BrokenRedis:
        async def setex(self, *a, **k):
            raise RuntimeError("redis down")

    # Must not raise — this runs on the webhook's critical path.
    await analytics.record_turn_context(_BrokenRedis(), "wamid.test", intent="faq")


# ── DPDP retention + erasure of the analytics layer (M7 release gate) ─────────


async def test_purge_redacts_analytics_free_text_but_keeps_scores(
    db: AsyncSession,
) -> None:
    """The split that makes long-range analytics and DPDP compatible.

    Free text derived from patient messages dies on the message clock; the
    derived scores that trend lines are computed from survive it.
    """
    from app.config import settings
    from app.services import whatsapp_retention_service as retention

    wa_id = _wa_id()
    old = datetime.now(timezone.utc) - timedelta(
        days=settings.WHATSAPP_MESSAGE_RETENTION_DAYS + 10
    )
    db.add(
        WhatsAppMessage(
            wa_id=wa_id, direction="inbound", message_type="text", status="received",
            body_text="do you do robotic surgery",
            meta_message_id=f"wamid.{uuid.uuid4().hex}", created_at=old,
        )
    )
    await db.flush()
    await analytics.process_pending(db, redis=None)

    conv = (await _conversations(db, wa_id))[0]
    row = (
        await db.execute(
            select(WhatsAppConversationAnalytics).where(
                WhatsAppConversationAnalytics.conversation_id == conv.id
            )
        )
    ).scalar_one()
    row.summary = "Patient asked about robotic surgery."
    row.unresolved_query = "do you do robotic surgery"
    await db.commit()

    await retention.purge_expired_messages(db)
    await db.refresh(row)

    # Free text gone…
    assert row.summary is None
    assert row.unresolved_query is None
    # …derived signal retained, so historical trends survive the purge.
    assert row.overall_sentiment is not None
    assert row.processing_status == WhatsAppAnalyticsStatus.done.value


async def test_purge_redaction_is_idempotent(db: AsyncSession) -> None:
    """A daily re-run must not keep re-counting rows it already redacted."""
    from app.config import settings
    from app.services import whatsapp_retention_service as retention

    wa_id = _wa_id()
    old = datetime.now(timezone.utc) - timedelta(
        days=settings.WHATSAPP_MESSAGE_RETENTION_DAYS + 10
    )
    db.add(
        WhatsAppMessage(
            wa_id=wa_id, direction="inbound", message_type="text", status="received",
            body_text="question", meta_message_id=f"wamid.{uuid.uuid4().hex}",
            created_at=old,
        )
    )
    await db.flush()
    await analytics.process_pending(db, redis=None)

    conv = (await _conversations(db, wa_id))[0]
    row = (
        await db.execute(
            select(WhatsAppConversationAnalytics).where(
                WhatsAppConversationAnalytics.conversation_id == conv.id
            )
        )
    ).scalar_one()
    row.summary = "something"
    await db.commit()

    first = await retention._redact_expired_analytics_text(db, datetime.now(timezone.utc))
    await db.commit()
    second = await retention._redact_expired_analytics_text(db, datetime.now(timezone.utc))
    assert first >= 1
    assert second == 0


async def test_erasure_removes_analytics_for_unshared_number(db: AsyncSession) -> None:
    from app.models.patient import Patient
    from app.models.user import User, UserRole
    from app.models.whatsapp_link import WhatsAppLink
    from app.services import whatsapp_retention_service as retention

    wa_id = _wa_id()
    user = User(mobile=f"9{uuid.uuid4().int % 10**9:09d}", role=UserRole.patient, is_active=True)
    db.add(user)
    await db.flush()
    patient = Patient(
        user_id=user.id, full_name="Test Patient", ai_health_score=70, ai_score_delta=0
    )
    db.add(patient)
    await db.flush()
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=patient.id, link_method="auto_verified_phone"))
    await _msg(db, wa_id=wa_id, body="hello", minutes_ago=5)
    await analytics.process_pending(db, redis=None)

    assert len(await _conversations(db, wa_id)) == 1

    counts = await retention.erase_patient_whatsapp_data(db, patient.id)

    assert counts["conversations"] == 1
    assert counts["contact_profiles"] == 1
    assert await _conversations(db, wa_id) == []
    remaining = (
        await db.execute(
            select(WhatsAppContactProfile).where(WhatsAppContactProfile.wa_id == wa_id)
        )
    ).scalars().all()
    assert remaining == []


async def test_erasure_keeps_shared_number_analytics_but_unlinks_patient(
    db: AsyncSession,
) -> None:
    """A family number still serving another patient keeps its conversations."""
    from app.models.patient import Patient
    from app.models.user import User, UserRole
    from app.models.whatsapp_link import WhatsAppLink
    from app.services import whatsapp_retention_service as retention

    wa_id = _wa_id()
    patients = []
    for name in ("Patient A", "Patient B"):
        user = User(
            mobile=f"9{uuid.uuid4().int % 10**9:09d}", role=UserRole.patient, is_active=True
        )
        db.add(user)
        await db.flush()
        p = Patient(user_id=user.id, full_name=name, ai_health_score=70, ai_score_delta=0)
        db.add(p)
        await db.flush()
        db.add(WhatsAppLink(wa_id=wa_id, patient_id=p.id, link_method="auto_verified_phone"))
        patients.append(p)
    await db.flush()

    await _msg(db, wa_id=wa_id, body="shared family number", minutes_ago=5)
    await analytics.process_pending(db, redis=None)

    counts = await retention.erase_patient_whatsapp_data(db, patients[0].id)

    # The other patient's history must survive intact.
    assert counts["conversations"] == 0
    convs = await _conversations(db, wa_id)
    assert len(convs) == 1
    # …but it must no longer point at the erased patient.
    assert convs[0].patient_id != patients[0].id
