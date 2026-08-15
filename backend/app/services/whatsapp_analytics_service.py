"""Aria-on-WhatsApp analytics pipeline (Phase 7) — stitching + intelligence.

Turns the flat ``whatsapp_messages`` transport log into conversations, per-turn
telemetry, and derived intelligence for the WhatsApp Command Centre.

The one hard constraint this module is built around
---------------------------------------------------
``routers/whatsapp.py`` processes every inbound message — *including the LLM
call* — synchronously, inside the Meta webhook request, before the 200 ack.
Meta disables a webhook subscription that stops answering quickly, so the
ingress path has no latency budget left to spend. **Nothing in this module may
ever be awaited from the webhook request.** The only thing the hot path does is
drop a small dict into Redis (:func:`record_turn_context`) and call
:func:`schedule_ingest`, which is fire-and-forget.

Three tiers, matching ``voice_analytics_service``'s proven shape:

1. **Hot path** — capture only what is already in hand: a ``perf_counter``
   delta, and the ``intent`` / ``language`` / ``requires_handoff`` values
   ``aria_service.run_chat`` already returns and the adapter already routes on
   but previously discarded to structlog. No new LLM call, no new DB round-trip.
2. **Near-real-time** — :func:`schedule_ingest` spawns a task with its OWN
   session (never the request session) for a fresh dashboard within seconds.
3. **Sweeper** — ``tasks/whatsapp_analytics_drain`` calls
   :func:`process_pending` on an interval, catching anything the immediate task
   missed (process restart, swallowed failure). Guarantees eventual completeness.

Why the stitcher is pull-based (scan for ``conversation_id IS NULL``) rather
than push-based (a task per message)
-------------------------------------------------------------------------------
A pull-based stitcher is idempotent by construction, self-healing after any
outage, and handles inbound and outbound uniformly — an outbound-only reminder
blast with no reply is stitched by the same code path as a live chat. It also
means :func:`schedule_ingest` can be a bare "wake up now" signal with no
arguments and no per-message task fan-out.

Offline-first
-------------
The deterministic analyser (``conversation_lexicon``) always produces a complete
result, so a conversation is analysed with zero setup and zero cost. A local
Ollama model is a quality upgrade when ``WHATSAPP_ANALYTICS_MODEL`` is set; on
any failure it silently falls back. There is deliberately **no cloud tier**
(owner decision, 2026-08-15) — patient message text never leaves the machine.

HITL boundary (root ``CLAUDE.md`` rule #2)
------------------------------------------
This is observability telemetry over a channel transport log, not a
patient-record mutation, so it is auto-persisted with no accept/reject gate —
the same stance ``voice_call_analytics`` documents. Rule #2 *would* apply the
moment any of this is written into a patient record or surfaced as a suggested
reply; it must not be, without a gate.

DPDP: raw ``wa_id`` values never reach structlog — only a redacted last-4
suffix, the same minimisation the rest of the WhatsApp phases apply.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import structlog
from sqlalchemy import Integer, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import ollama_client
from app.config import settings
from app.models.notification import NotificationEventType
from app.models.user import User, UserRole
from app.models.whatsapp_analytics import (
    WhatsAppAnalyticsEvent,
    WhatsAppAnalyticsEventType,
    WhatsAppAnalyticsStatus,
    WhatsAppContactProfile,
    WhatsAppConversation,
    WhatsAppConversationAnalytics,
    WhatsAppConversationEndReason,
    WhatsAppConversationStatus,
    WhatsAppLifecycleStage,
    WhatsAppMessageAnalytics,
    WhatsAppResolution,
    WhatsAppSentiment,
)
from app.models.whatsapp_link import WhatsAppLink
from app.models.whatsapp_message import WhatsAppDirection, WhatsAppMessage
from app.services import conversation_lexicon, notification_service

log = structlog.get_logger()

_TURN_CTX_PREFIX = "whatsapp_turn_ctx"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _redact(wa_id: str) -> str:
    """Last-4-digits-only form for logs — never log a full WhatsApp number."""
    if not wa_id or len(wa_id) <= 4:
        return "***"
    return f"...{wa_id[-4:]}"


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    """Coerce a possibly-naive DB timestamp to UTC-aware.

    SQLite returns naive datetimes even for ``DateTime(timezone=True)`` columns,
    so comparing a stored timestamp against :func:`_now` raises TypeError in the
    test suite while working fine on Postgres. Normalising on read keeps the
    window arithmetic identical on both backends.
    """
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _window() -> timedelta:
    """Meta's customer-service window — the conversation boundary.

    Reuses ``WHATSAPP_ARIA_SESSION_WINDOW_HOURS`` (24) rather than adding a
    competing setting, so "one conversation" on the dashboard is exactly one
    Meta-billed conversation.
    """
    return timedelta(hours=settings.WHATSAPP_ARIA_SESSION_WINDOW_HOURS)


def cost_micro_inr(prompt_tokens: int, completion_tokens: int) -> int:
    """Indicative LLM spend in micro-rupees (₹1 = 1_000_000).

    Integer arithmetic throughout: money summed as Float across thousands of
    rows accumulates representation error. Display-only — Meta's own
    per-conversation billing is separate and authoritative for finance.
    """
    return (
        prompt_tokens * settings.WHATSAPP_ANALYTICS_COST_PER_1K_PROMPT_MICRO_INR
        + completion_tokens * settings.WHATSAPP_ANALYTICS_COST_PER_1K_COMPLETION_MICRO_INR
    ) // 1000


# ── Hot path: turn-context capture (Redis, fire-and-forget) ──────────────────


async def record_turn_context(
    redis: Any,
    inbound_meta_message_id: str,
    *,
    intent: Optional[str] = None,
    language: Optional[str] = None,
    requires_handoff: bool = False,
    llm_latency_ms: Optional[int] = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    graph_path: Optional[list[str]] = None,
) -> None:
    """Stash per-turn telemetry for the stitcher to collect later. Never raises.

    Keyed by the *inbound* Meta message id because that is the one identifier
    the Aria adapter reliably holds at the moment the turn completes — the
    outbound id does not exist until Meta accepts the reply.

    Every failure is swallowed: this runs on the webhook's critical path, and a
    Redis blip must never cost a patient their answer. Losing a turn's telemetry
    degrades a dashboard number; failing the webhook degrades the product.
    """
    if not inbound_meta_message_id:
        return
    payload = {
        "intent": intent,
        "language": language,
        "requires_handoff": requires_handoff,
        "llm_latency_ms": llm_latency_ms,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "provider": provider,
        "model": model,
        "graph_path": graph_path or [],
    }
    try:
        await redis.setex(
            f"{_TURN_CTX_PREFIX}:{inbound_meta_message_id}",
            settings.WHATSAPP_ANALYTICS_TURN_CTX_TTL_SECONDS,
            json.dumps(payload),
        )
    except Exception as exc:  # noqa: BLE001 — telemetry must never break the reply
        log.warning("whatsapp_turn_ctx_store_failed", error=str(exc))


async def _pop_turn_context(redis: Any, meta_message_id: Optional[str]) -> dict[str, Any]:
    """Read (and delete) a stored turn context. Returns ``{}`` when absent."""
    if not redis or not meta_message_id:
        return {}
    key = f"{_TURN_CTX_PREFIX}:{meta_message_id}"
    try:
        raw = await redis.get(key)
        if not raw:
            return {}
        await redis.delete(key)
        return json.loads(raw if isinstance(raw, str) else raw.decode())
    except Exception as exc:  # noqa: BLE001
        log.warning("whatsapp_turn_ctx_read_failed", error=str(exc))
        return {}


def schedule_ingest() -> None:
    """Fire-and-forget "wake up now" for the stitcher. Safe to call anywhere.

    Spawns a task with its OWN session — never the caller's request session,
    which the webhook commits and closes the moment it acks Meta. Any failure is
    swallowed; the sweeper is the safety net. In a sync context with no running
    loop (a test, a CLI script) this is a no-op and the sweeper handles it.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    loop.create_task(_ingest_isolated())


async def _ingest_isolated() -> None:
    from app.database import AsyncSessionLocal
    from app.redis_client import get_redis_client

    try:
        redis = get_redis_client()
        async with AsyncSessionLocal() as db:
            await process_pending(db, redis)
    except Exception as exc:  # noqa: BLE001 — sweeper retries
        log.warning("whatsapp_analytics_immediate_failed", error=str(exc))


# ── Conversation stitching ───────────────────────────────────────────────────


async def _resolve_conversation(
    db: AsyncSession, wa_id: str, at: datetime, *, entry_stage: Optional[str] = None
) -> WhatsAppConversation:
    """Return the open conversation for ``wa_id`` at ``at``, or start a new one.

    A conversation stays open while messages keep arriving inside Meta's 24h
    window; a longer gap starts a fresh one. Because the stitcher replays
    messages in ``created_at`` order, this reconstructs the same boundaries for
    a live stream and for a historical backfill.
    """
    conv = (
        await db.execute(
            select(WhatsAppConversation)
            .where(
                WhatsAppConversation.wa_id == wa_id,
                WhatsAppConversation.status == WhatsAppConversationStatus.active.value,
            )
            .order_by(WhatsAppConversation.last_message_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if conv is not None and at - (_aware(conv.last_message_at) or at) <= _window():
        return conv

    if conv is not None:
        # The window lapsed — close the stale one before opening its successor.
        await _close_conversation(
            db, conv, reason=WhatsAppConversationEndReason.window_expired.value
        )

    patient_id = (
        await db.execute(
            select(WhatsAppLink.patient_id).where(WhatsAppLink.wa_id == wa_id).limit(1)
        )
    ).scalar_one_or_none()

    conv = WhatsAppConversation(
        wa_id=wa_id,
        patient_id=patient_id,
        status=WhatsAppConversationStatus.active.value,
        entry_stage=entry_stage,
        started_at=at,
        last_message_at=at,
        prompt_version=settings.WHATSAPP_ANALYTICS_PROMPT_VERSION,
    )
    db.add(conv)
    await db.flush()

    db.add(
        WhatsAppAnalyticsEvent(
            event_type=WhatsAppAnalyticsEventType.conversation_started.value,
            wa_id=wa_id,
            conversation_id=conv.id,
            step=0,
            occurred_at=at,
        )
    )
    # Seed the analytics row immediately so the conversation is always listed on
    # the dashboard, even if every analyser is offline (offline-first).
    db.add(
        WhatsAppConversationAnalytics(
            conversation_id=conv.id,
            processing_status=WhatsAppAnalyticsStatus.pending.value,
        )
    )
    return conv


async def _close_conversation(
    db: AsyncSession, conv: WhatsAppConversation, *, reason: str
) -> None:
    """Mark a conversation closed and stamp its duration."""
    ended = _aware(conv.last_message_at) or _now()
    started = _aware(conv.started_at) or ended
    conv.status = (
        WhatsAppConversationStatus.escalated.value
        if conv.escalated
        else WhatsAppConversationStatus.closed.value
    )
    conv.end_reason = reason
    conv.ended_at = ended
    conv.duration_seconds = max(0, int((ended - started).total_seconds()))
    # Re-queue analysis: the conversation is only now complete, so the summary
    # and resolution computed mid-flight (if any) were provisional.
    row = (
        await db.execute(
            select(WhatsAppConversationAnalytics).where(
                WhatsAppConversationAnalytics.conversation_id == conv.id
            )
        )
    ).scalar_one_or_none()
    if row is not None and row.processing_status == WhatsAppAnalyticsStatus.done.value:
        row.processing_status = WhatsAppAnalyticsStatus.pending.value


async def stitch_pending_messages(
    db: AsyncSession, redis: Any = None, limit: Optional[int] = None
) -> int:
    """Assign conversations to messages that don't have one yet.

    Pull-based and idempotent: it only ever selects rows where
    ``conversation_id IS NULL``, so running it twice, or concurrently with the
    immediate task, cannot double-count. Returns the number of messages stitched.

    Processed in ``created_at`` order because conversation boundaries depend on
    the gap between consecutive messages — out-of-order replay would invent
    conversations that never happened.
    """
    batch = limit or settings.WHATSAPP_ANALYTICS_BATCH_SIZE
    messages = (
        (
            await db.execute(
                select(WhatsAppMessage)
                .where(WhatsAppMessage.conversation_id.is_(None))
                .order_by(WhatsAppMessage.created_at.asc())
                .limit(batch)
            )
        )
        .scalars()
        .all()
    )
    if not messages:
        return 0

    touched: set[str] = set()
    for msg in messages:
        at = _aware(msg.created_at) or _now()
        conv = await _resolve_conversation(db, msg.wa_id, at)

        msg.conversation_id = conv.id
        conv.message_count += 1
        # Sequence is the running message count — safe because messages are
        # replayed in created_at order, so seq and chronology never disagree.
        msg.seq = conv.message_count

        if msg.direction == WhatsAppDirection.inbound.value:
            conv.inbound_count += 1
            conv.turn_count += 1
        else:
            conv.outbound_count += 1

        if at > (_aware(conv.last_message_at) or at):
            conv.last_message_at = at

        ctx = await _pop_turn_context(redis, msg.meta_message_id)
        await _record_message_analytics(db, msg, conv, ctx)
        touched.add(msg.wa_id)

    await db.commit()
    log.info("whatsapp_analytics_stitched", messages=len(messages), contacts=len(touched))
    return len(messages)


async def _record_message_analytics(
    db: AsyncSession,
    msg: WhatsAppMessage,
    conv: WhatsAppConversation,
    ctx: dict[str, Any],
) -> None:
    """Create the per-message analytics row (Tier-0 scored, immediately useful).

    Idempotent on ``message_id``: a re-stitch updates the existing row rather
    than inserting a duplicate, which matters because the sweeper and the
    immediate task can both reach the same message.
    """
    existing = (
        await db.execute(
            select(WhatsAppMessageAnalytics).where(
                WhatsAppMessageAnalytics.message_id == msg.id
            )
        )
    ).scalar_one_or_none()
    row = existing or WhatsAppMessageAnalytics(message_id=msg.id)
    row.conversation_id = conv.id

    score = conversation_lexicon.score_text(msg.body_text or "")
    inbound = msg.direction == WhatsAppDirection.inbound.value

    # Sentiment is only meaningful for what the *contact* said — scoring the
    # bot's own replies would measure our copywriting, not their experience.
    if inbound:
        row.sentiment = score.sentiment
        row.sentiment_score = score.sentiment_score
        row.frustration_score = score.frustration_score
        row.escalation_requested = score.wants_human
        if score.wants_human:
            db.add(
                WhatsAppAnalyticsEvent(
                    event_type=WhatsAppAnalyticsEventType.escalation_requested.value,
                    wa_id=msg.wa_id,
                    conversation_id=conv.id,
                    occurred_at=_aware(msg.created_at) or _now(),
                )
            )
    else:
        row.is_fallback = conversation_lexicon.looks_like_fallback(msg.body_text or "")
        if row.is_fallback and not existing:
            conv.fallback_count += 1
            db.add(
                WhatsAppAnalyticsEvent(
                    event_type=WhatsAppAnalyticsEventType.fallback_triggered.value,
                    wa_id=msg.wa_id,
                    conversation_id=conv.id,
                    occurred_at=_aware(msg.created_at) or _now(),
                )
            )

    # Turn context captured on the hot path (present only for Aria-answered
    # turns; template sends and button taps legitimately have none).
    if ctx:
        row.intent = ctx.get("intent") or row.intent
        row.llm_latency_ms = ctx.get("llm_latency_ms")
        row.llm_provider = ctx.get("provider")
        row.llm_model = ctx.get("model")
        row.prompt_tokens = int(ctx.get("prompt_tokens") or 0)
        row.completion_tokens = int(ctx.get("completion_tokens") or 0)
        row.cost_micro_inr = cost_micro_inr(row.prompt_tokens, row.completion_tokens)
        row.graph_path = ctx.get("graph_path") or []
        if ctx.get("language") and not conv.language:
            conv.language = ctx["language"]
        if ctx.get("requires_handoff"):
            row.escalation_requested = True
            conv.escalated = True
            conv.escalation_reason = conv.escalation_reason or "aria_handoff"
        if not existing:
            conv.prompt_tokens += row.prompt_tokens
            conv.completion_tokens += row.completion_tokens
            conv.cost_micro_inr += row.cost_micro_inr

    row.analyzer = "rules"
    row.processing_status = WhatsAppAnalyticsStatus.done.value
    row.processed_at = _now()
    if existing is None:
        db.add(row)


async def close_stale_conversations(db: AsyncSession) -> int:
    """Close conversations whose Meta window lapsed. Returns how many closed."""
    cutoff = _now() - _window()
    stale = (
        (
            await db.execute(
                select(WhatsAppConversation).where(
                    WhatsAppConversation.status == WhatsAppConversationStatus.active.value,
                    WhatsAppConversation.last_message_at < cutoff,
                )
            )
        )
        .scalars()
        .all()
    )
    for conv in stale:
        await _close_conversation(
            db, conv, reason=WhatsAppConversationEndReason.window_expired.value
        )
    if stale:
        await db.commit()
        log.info("whatsapp_conversations_closed", count=len(stale))
    return len(stale)


# ── Conversation-level intelligence (Tier 0 rules → Tier 1 Ollama) ───────────

_OLLAMA_SYSTEM = (
    "You analyse a WhatsApp support conversation between a hospital's assistant "
    "and a patient in India (English, Hindi, or romanised Hinglish). Reply with "
    "ONLY a JSON object with keys: sentiment (one of positive, neutral, "
    "negative, frustrated), sentiment_score (float -1..1), primary_intent (a "
    "short snake_case label), resolution (one of resolved, escalated, "
    "abandoned, unknown), summary (max 200 chars, factual), unresolved_query "
    "(the patient's unanswered question, or empty string), topics (array of at "
    "most 3 short labels). Judge sentiment on the patient's satisfaction with "
    "the SERVICE, not on how unwell they are."
)


async def analyse_conversation(db: AsyncSession, conversation_id: uuid.UUID) -> bool:
    """Compute derived intelligence for one conversation. Never raises.

    Rules first (always complete), Ollama second (upgrade when reachable).
    Idempotent via a ``pending → processing → done`` transition, so the
    immediate task and the sweeper can both run without double-processing harm.
    """
    conv = (
        await db.execute(
            select(WhatsAppConversation).where(WhatsAppConversation.id == conversation_id)
        )
    ).scalar_one_or_none()
    if conv is None:
        return False

    row = (
        await db.execute(
            select(WhatsAppConversationAnalytics).where(
                WhatsAppConversationAnalytics.conversation_id == conversation_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = WhatsAppConversationAnalytics(conversation_id=conversation_id)
        db.add(row)
        await db.flush()
    if row.processing_status == WhatsAppAnalyticsStatus.done.value:
        return False

    row.processing_status = WhatsAppAnalyticsStatus.processing.value
    await db.flush()

    messages = (
        (
            await db.execute(
                select(WhatsAppMessage)
                .where(WhatsAppMessage.conversation_id == conversation_id)
                .order_by(WhatsAppMessage.seq.asc(), WhatsAppMessage.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    turn_rows = (
        (
            await db.execute(
                select(WhatsAppMessageAnalytics).where(
                    WhatsAppMessageAnalytics.conversation_id == conversation_id
                )
            )
        )
        .scalars()
        .all()
    )

    _apply_rule_based(conv, row, messages, turn_rows)

    if settings.WHATSAPP_ANALYTICS_MODEL:
        await _apply_ollama(row, conv, messages)

    row.processing_status = WhatsAppAnalyticsStatus.done.value
    row.processed_at = _now()

    await _maybe_alert(db, conv, row)
    await db.commit()
    return True


def _apply_rule_based(
    conv: WhatsAppConversation,
    row: WhatsAppConversationAnalytics,
    messages: list[WhatsAppMessage],
    turn_rows: list[WhatsAppMessageAnalytics],
) -> None:
    """Deterministic analysis — always produces a complete, usable result."""
    inbound_text = [
        m.body_text or "" for m in messages if m.direction == WhatsAppDirection.inbound.value
    ]

    scored = [t for t in turn_rows if t.sentiment_score is not None]
    trajectory = [round(float(t.sentiment_score or 0.0), 3) for t in scored]
    avg = sum(trajectory) / len(trajectory) if trajectory else 0.0
    frustration = max((float(t.frustration_score or 0.0) for t in turn_rows), default=0.0)

    # A single frustrated turn outweighs an otherwise-neutral average: the
    # conversation that ends badly is the one worth surfacing, and averaging
    # hides exactly that.
    if frustration >= 0.5:
        label = WhatsAppSentiment.frustrated.value
    elif avg <= -0.25:
        label = WhatsAppSentiment.negative.value
    elif avg >= 0.25:
        label = WhatsAppSentiment.positive.value
    else:
        label = WhatsAppSentiment.neutral.value

    row.overall_sentiment = label
    row.sentiment_score = round(avg, 3)
    row.sentiment_trajectory = trajectory

    intents = [t.intent for t in turn_rows if t.intent]
    row.intent_path = list(dict.fromkeys(intents))
    row.primary_intent = max(set(intents), key=intents.count) if intents else None

    repeats = conversation_lexicon.detect_repetition(inbound_text)
    wants_human = any(t.escalation_requested for t in turn_rows)

    if conv.escalated or wants_human:
        resolution = WhatsAppResolution.escalated.value
    elif conv.inbound_count and conv.outbound_count == 0:
        resolution = WhatsAppResolution.abandoned.value
    elif conv.fallback_count and conv.fallback_count >= max(1, conv.turn_count // 2):
        resolution = WhatsAppResolution.unknown.value
    elif conv.outbound_count > 0:
        resolution = WhatsAppResolution.resolved.value
    else:
        resolution = WhatsAppResolution.unknown.value
    row.resolution = resolution
    conv.resolution = resolution

    flags: list[str] = []
    if repeats:
        flags.append("repeat_question")
    if frustration >= 0.5:
        flags.append("frustration")
    if any(conversation_lexicon.score_text(t).is_emergency for t in inbound_text):
        flags.append("emergency_language")
    if any(conversation_lexicon.score_text(t).is_clinical_distress for t in inbound_text):
        flags.append("clinical_distress")
    if conv.fallback_count:
        flags.append("had_fallback")
    row.flags = flags

    # The last thing the contact asked when the bot never landed an answer —
    # this is what feeds the knowledge-gap queue.
    if conv.fallback_count and inbound_text:
        row.unresolved_query = inbound_text[-1][:500]

    row.provider = "rules"
    row.model_used = "lexicon-v1"


async def _apply_ollama(
    row: WhatsAppConversationAnalytics,
    conv: WhatsAppConversation,
    messages: list[WhatsAppMessage],
) -> None:
    """Upgrade the rule-based result with a local model. Silent on any failure.

    One batched call per conversation, never one per message — per-message LLM
    calls would multiply cost by turn count for strictly worse context.
    """
    transcript = "\n".join(
        f"{'PATIENT' if m.direction == WhatsAppDirection.inbound.value else 'BOT'}: "
        f"{(m.body_text or '').strip()[:500]}"
        for m in messages
        if (m.body_text or "").strip()
    )[:6000]
    if not transcript:
        return

    parsed = await ollama_client.chat_json(
        _OLLAMA_SYSTEM,
        transcript,
        model=settings.WHATSAPP_ANALYTICS_MODEL,
        base_url=settings.OLLAMA_BASE_URL,
        timeout=settings.WHATSAPP_ANALYTICS_TIMEOUT_SECONDS,
    )
    if not parsed:
        return

    valid_sentiment = {s.value for s in WhatsAppSentiment}
    valid_resolution = {r.value for r in WhatsAppResolution}

    if (s := parsed.get("sentiment")) in valid_sentiment:
        row.overall_sentiment = s
    if isinstance(parsed.get("sentiment_score"), (int, float)):
        row.sentiment_score = max(-1.0, min(1.0, float(parsed["sentiment_score"])))
    if (r := parsed.get("resolution")) in valid_resolution:
        row.resolution = r
        conv.resolution = r
    if isinstance(parsed.get("primary_intent"), str) and parsed["primary_intent"]:
        row.primary_intent = parsed["primary_intent"][:60]
    if isinstance(parsed.get("summary"), str):
        row.summary = parsed["summary"][:500] or None
    if isinstance(parsed.get("unresolved_query"), str):
        row.unresolved_query = parsed["unresolved_query"][:500] or row.unresolved_query
    if isinstance(parsed.get("topics"), list):
        row.topics = [str(t)[:60] for t in parsed["topics"][:3]]

    row.provider = "ollama"
    row.model_used = settings.WHATSAPP_ANALYTICS_MODEL


async def _maybe_alert(
    db: AsyncSession, conv: WhatsAppConversation, row: WhatsAppConversationAnalytics
) -> None:
    """Raise a front-desk notification for a conversation that went badly.

    Reuses the existing in-app notification system rather than inventing an
    alert channel — the same broadcast shape the Phase 4 Aria handoff uses. Only
    fires once per conversation: a flagged conversation that gets re-analysed
    (because it closed, say) must not re-page the desk.
    """
    threshold = settings.WHATSAPP_ANALYTICS_NEGATIVE_ALERT_THRESHOLD
    negative = (row.sentiment_score is not None and row.sentiment_score <= threshold) or (
        row.overall_sentiment == WhatsAppSentiment.frustrated.value
    )
    if not negative or "alerted" in (row.flags or []):
        return

    already = (
        await db.execute(
            select(func.count())
            .select_from(WhatsAppAnalyticsEvent)
            .where(
                WhatsAppAnalyticsEvent.conversation_id == conv.id,
                WhatsAppAnalyticsEvent.event_type
                == WhatsAppAnalyticsEventType.escalation_requested.value,
            )
        )
    ).scalar_one()

    staff = (
        (await db.execute(select(User).where(User.role == UserRole.front_desk))).scalars().all()
    )
    for user in staff:
        notification_service.enqueue_notification(
            db,
            user_id=user.id,
            event_type=NotificationEventType.whatsapp_negative_sentiment.value,
            title_en="Negative WhatsApp conversation flagged",
            title_hi="नकारात्मक WhatsApp बातचीत चिह्नित",
            message_en=(
                f"A WhatsApp conversation ({_redact(conv.wa_id)}) was scored "
                f"{row.overall_sentiment}. Review it in the WhatsApp Centre."
            ),
            message_hi=(
                f"एक WhatsApp बातचीत ({_redact(conv.wa_id)}) को "
                f"{row.overall_sentiment} आंका गया। WhatsApp सेंटर में देखें।"
            ),
            action_url="/whatsapp-centre",
            # Redacted suffix only — never the raw number (DPDP).
            metadata={"wa_id_suffix": _redact(conv.wa_id), "prior_escalations": already},
        )
    row.flags = [*(row.flags or []), "alerted"]
    log.info("whatsapp_negative_alert", wa_id_suffix=_redact(conv.wa_id))


# ── Contact profile rollup ───────────────────────────────────────────────────


async def refresh_contact_profile(db: AsyncSession, wa_id: str) -> None:
    """Recompute one contact's rollup from source tables. Fully derived."""
    profile = (
        await db.execute(
            select(WhatsAppContactProfile).where(WhatsAppContactProfile.wa_id == wa_id)
        )
    ).scalar_one_or_none()
    if profile is None:
        profile = WhatsAppContactProfile(wa_id=wa_id)
        db.add(profile)

    agg = (
        await db.execute(
            select(
                func.count(WhatsAppConversation.id),
                func.sum(WhatsAppConversation.message_count),
                func.min(WhatsAppConversation.started_at),
                func.max(WhatsAppConversation.last_message_at),
                # CAST rather than SUM(boolean): Postgres refuses to sum a
                # boolean, and SQLite would silently do the wrong thing.
                func.sum(func.cast(WhatsAppConversation.escalated, Integer)),
            ).where(WhatsAppConversation.wa_id == wa_id)
        )
    ).one()
    conv_count, msg_count, first_seen, last_seen, escalations = agg

    profile.conversation_count = int(conv_count or 0)
    profile.message_count = int(msg_count or 0)
    profile.first_seen_at = _aware(first_seen)
    profile.last_seen_at = _aware(last_seen)
    profile.escalation_count = int(escalations or 0)

    sentiment_agg = (
        await db.execute(
            select(
                func.avg(WhatsAppConversationAnalytics.sentiment_score),
                func.count(WhatsAppConversationAnalytics.id).filter(
                    WhatsAppConversationAnalytics.overall_sentiment.in_(
                        (WhatsAppSentiment.negative.value, WhatsAppSentiment.frustrated.value)
                    )
                ),
            )
            .select_from(WhatsAppConversationAnalytics)
            .join(
                WhatsAppConversation,
                WhatsAppConversation.id == WhatsAppConversationAnalytics.conversation_id,
            )
            .where(WhatsAppConversation.wa_id == wa_id)
        )
    ).one()
    avg_sentiment, negative_count = sentiment_agg
    profile.avg_sentiment_score = (
        round(float(avg_sentiment), 3) if avg_sentiment is not None else None
    )
    profile.negative_conversation_count = int(negative_count or 0)

    lang = (
        await db.execute(
            select(WhatsAppConversation.language)
            .where(
                WhatsAppConversation.wa_id == wa_id,
                WhatsAppConversation.language.is_not(None),
            )
            .order_by(WhatsAppConversation.last_message_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    profile.preferred_language = lang

    profile.patient_id = (
        await db.execute(
            select(WhatsAppLink.patient_id).where(WhatsAppLink.wa_id == wa_id).limit(1)
        )
    ).scalar_one_or_none()

    # Lifecycle from recency — the cut points match the dashboard's 7/30-day
    # windows so "active" on a KPI card and "active" here mean the same thing.
    last = _aware(profile.last_seen_at)
    if last is None:
        profile.lifecycle_stage = WhatsAppLifecycleStage.new.value
    else:
        age_days = (_now() - last).days
        if profile.conversation_count <= 1 and age_days <= 7:
            profile.lifecycle_stage = WhatsAppLifecycleStage.new.value
        elif age_days <= 30:
            profile.lifecycle_stage = WhatsAppLifecycleStage.active.value
        elif age_days <= 90:
            profile.lifecycle_stage = WhatsAppLifecycleStage.dormant.value
        else:
            profile.lifecycle_stage = WhatsAppLifecycleStage.churned.value


# ── Orchestration ────────────────────────────────────────────────────────────


async def process_pending(db: AsyncSession, redis: Any = None) -> dict[str, int]:
    """One full pipeline pass: stitch → close stale → analyse → roll up.

    Called by both the immediate fire-and-forget task and the periodic sweeper.
    Every stage is independently idempotent, so overlapping runs are safe.
    Returns per-stage counts for the sweeper's log line.
    """
    stitched = await stitch_pending_messages(db, redis)
    closed = await close_stale_conversations(db)

    pending_ids = (
        (
            await db.execute(
                select(WhatsAppConversationAnalytics.conversation_id)
                .where(
                    WhatsAppConversationAnalytics.processing_status.in_(
                        (
                            WhatsAppAnalyticsStatus.pending.value,
                            WhatsAppAnalyticsStatus.processing.value,
                        )
                    )
                )
                .limit(settings.WHATSAPP_ANALYTICS_BATCH_SIZE)
            )
        )
        .scalars()
        .all()
    )

    analysed = 0
    for conv_id in pending_ids:
        try:
            if await analyse_conversation(db, conv_id):
                analysed += 1
        except Exception as exc:  # noqa: BLE001 — one bad row must not stop the batch
            await db.rollback()
            log.warning("whatsapp_conversation_analysis_failed", error=str(exc))
            await db.execute(
                update(WhatsAppConversationAnalytics)
                .where(WhatsAppConversationAnalytics.conversation_id == conv_id)
                .values(processing_status=WhatsAppAnalyticsStatus.failed.value)
            )
            await db.commit()

    if stitched or analysed:
        contacts = (
            (
                await db.execute(
                    select(WhatsAppConversation.wa_id)
                    .where(
                        WhatsAppConversation.updated_at
                        >= _now()
                        - timedelta(seconds=settings.WHATSAPP_ANALYTICS_INTERVAL_SECONDS * 3)
                    )
                    .distinct()
                    .limit(settings.WHATSAPP_ANALYTICS_BATCH_SIZE)
                )
            )
            .scalars()
            .all()
        )
        for wa_id in contacts:
            await refresh_contact_profile(db, wa_id)
        await db.commit()

    return {"stitched": stitched, "closed": closed, "analysed": analysed}
