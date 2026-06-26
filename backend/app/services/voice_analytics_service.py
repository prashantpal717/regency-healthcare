"""Post-call analytics pipeline for the Aria-Voice agent (Phase 3).

Turns each finished call's transcript into structured intelligence — intent,
sentiment, entities, resolution, and flags — and fills the ``voice_call_analytics``
row that ``record_call_end`` seeded as ``pending``.

Design principles
-----------------
- **Offline-first.** The deterministic rule-based analyser
  (:func:`_rule_based`) always produces a complete result, so a call is
  analysed even with no model running. A local **Ollama** model (sovereignty-
  safe, on-device) is used as a quality upgrade *when configured and reachable*
  (``settings.VOICE_ANALYTICS_MODEL``); on any failure it silently falls back.
- **No OpenAI / no cloud.** Caller transcripts never leave the machine (DPDP).
- **Idempotent.** ``analyze_call`` skips rows already ``done`` and uses a
  pending → processing → done transition, so the immediate post-call task and
  the periodic sweeper can both run without double-processing harm.
- **Auto-persisted telemetry, not a patient mutation.** No HITL gate (root
  ``CLAUDE.md`` rule #2 is about patient-record mutations); this never writes
  back to a patient record.

Two entry points drive it:
- :func:`schedule_analysis` — fire-and-forget, called from ``record_call_end``
  for near-real-time dashboard updates.
- :func:`process_pending` — the APScheduler sweeper (``tasks/voice_analytics_drain``)
  that catches anything missed (restart, immediate-task failure).
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.aria.doctor_lookup import (
    CITY_KEYWORDS,
    SPECIALTY_KEYWORDS,
    SPECIALTY_KEYWORDS_HI,
    _first_match,
)
from app.config import settings
from app.models.voice_call import (
    VoiceAnalyticsStatus,
    VoiceCall,
    VoiceCallAnalytics,
    VoiceCallStatus,
    VoiceCallTurn,
    VoiceResolution,
    VoiceSentiment,
    VoiceTurnRole,
)
from app.services import queue_events, voice_service

log = structlog.get_logger()


# ── Keyword lexicons (EN + HI) ───────────────────────────────────────────────

_EMERGENCY = (
    "emergency", "ambulance", "accident", "bleeding", "unconscious", "chest pain",
    "इमरजेंसी", "एम्बुलेंस", "दुर्घटना", "खून", "बेहोश", "सीने में दर्द", "साँस नहीं",
)
_CLINICAL = (
    "symptom", "medicine", "dosage", "treatment", "diagnos", "prescription", "pain",
    "fever", "दवा", "इलाज", "लक्षण", "खुराक", "बुखार", "दर्द", "बीमारी",
)
_HUMAN_REQUEST = (
    "human", "agent", "representative", "talk to someone", "real person",
    "इंसान", "एजेंट", "बात करनी", "किसी से बात",
)
_APPOINTMENT = (
    "appointment", "book", "booking", "schedule", "slot", "opd",
    "अपॉइंटमेंट", "बुक", "ओपीडी", "समय लेना",
)
_FACILITY = (
    "hospital", "branch", "location", "address", "where", "facilit", "centre", "center",
    "अस्पताल", "शाखा", "पता", "कहाँ", "कहां", "लोकेशन",
)
_VISITING = (
    "visiting", "visit hour", "visiting hour", "meeting time", "milne",
    "मिलने का समय", "विजिटिंग", "मुलाकात",
)
_BILLING = (
    "bill", "payment", "cost", "charge", "fee", "insurance", "tpa", "cashless", "claim",
    "बिल", "भुगतान", "खर्च", "शुल्क", "बीमा", "कैशलेस", "क्लेम", "पैसे",
)
_PACKAGE = (
    "package", "health checkup", "check-up", "screening", "preventive",
    "पैकेज", "जांच", "जाँच", "हेल्थ चेकअप",
)
_POSITIVE = (
    "thank", "thanks", "great", "good", "helpful", "perfect", "appreciate", "nice",
    "धन्यवाद", "शुक्रिया", "अच्छा", "बढ़िया", "ठीक", "सही", "बहुत अच्छा", "शानदार",
)
_NEGATIVE = (
    "bad", "wrong", "angry", "frustrat", "useless", "terrible", "complaint", "problem",
    "worst", "poor", "बेकार", "गलत", "गुस्सा", "परेशान", "समस्या", "शिकायत", "बुरा", "खराब",
)


def _has(text: str, words: tuple[str, ...]) -> bool:
    return any(w in text for w in words)


def _count(text: str, words: tuple[str, ...]) -> int:
    return sum(text.count(w) for w in words)


# Intent detection order matters — earlier = higher priority.
def _detect_intent(text_lower: str, text_raw: str) -> str:
    if _has(text_lower, _EMERGENCY):
        return "emergency"
    has_specialty = bool(
        _first_match(text_lower, SPECIALTY_KEYWORDS) or _first_match(text_raw, SPECIALTY_KEYWORDS_HI)
    )
    if _has(text_lower, _APPOINTMENT):
        return "appointment"
    if has_specialty or _has(text_lower, ("doctor", "specialist", "consultant", "डॉक्टर", "विशेषज्ञ")):
        return "doctor_availability"
    if _has(text_lower, _VISITING):
        return "visiting_hours"
    if _has(text_lower, _BILLING):
        return "billing_insurance"
    if _has(text_lower, _PACKAGE):
        return "health_package"
    if _has(text_lower, _FACILITY):
        return "facility_info"
    if _has(text_lower, _CLINICAL):
        return "clinical_query"
    return "general_inquiry"


# ── Rule-based analyser (always available) ───────────────────────────────────


def _rule_based(call: VoiceCall, caller_text: str, agent_count: int) -> dict[str, Any]:
    """Deterministic analysis from the transcript + call metadata. Never fails."""
    lower = caller_text.lower()

    intent = _detect_intent(lower, caller_text)

    # Entities — reuse the Aria keyword tables (specialty / city).
    specialty = _first_match(lower, SPECIALTY_KEYWORDS) or _first_match(caller_text, SPECIALTY_KEYWORDS_HI)
    city = _first_match(lower, CITY_KEYWORDS) or _first_match(caller_text, CITY_KEYWORDS)
    entities: dict[str, Any] = {"intent": intent}
    if specialty:
        entities["specialty"] = specialty
        entities["department"] = specialty.replace("-", " ")
    if city:
        entities["city"] = city

    # Sentiment — lexicon counts over caller speech.
    pos, neg = _count(lower, _POSITIVE), _count(lower, _NEGATIVE)
    denom = pos + neg + 2
    score = round((pos - neg) / denom, 3)
    if score > 0.15:
        sentiment = VoiceSentiment.positive.value
    elif score < -0.15:
        sentiment = VoiceSentiment.negative.value
    else:
        sentiment = VoiceSentiment.neutral.value

    # Resolution — call status wins; otherwise infer escalation.
    out_of_scope = intent in ("emergency", "clinical_query")
    wants_human = _has(lower, _HUMAN_REQUEST)
    if call.status == VoiceCallStatus.failed.value:
        resolution = VoiceResolution.failed.value
    elif call.status == VoiceCallStatus.dropped.value:
        resolution = VoiceResolution.dropped.value
    elif call.escalated or out_of_scope or wants_human or call.status == VoiceCallStatus.escalated.value:
        resolution = VoiceResolution.escalated.value
    else:
        resolution = VoiceResolution.resolved.value

    # Flags.
    flags: list[str] = []
    if out_of_scope:
        flags.append("out_of_scope")
    if _has(lower, _EMERGENCY) or sentiment == VoiceSentiment.negative.value:
        flags.append("patient_distress")
    if call.status == VoiceCallStatus.failed.value or agent_count == 0:
        flags.append("system_failure")
    if sentiment == VoiceSentiment.negative.value:
        flags.append("negative_sentiment")

    summary = _summary(intent, specialty, city, resolution)

    return {
        "intent": intent,
        "intent_confidence": 0.6,
        "sentiment": sentiment,
        "sentiment_score": score,
        "resolution": resolution,
        "entities": entities,
        "flags": flags,
        "summary": summary,
    }


_INTENT_LABEL = {
    "emergency": "an emergency",
    "appointment": "booking an appointment",
    "doctor_availability": "doctor availability",
    "visiting_hours": "visiting hours",
    "billing_insurance": "billing / insurance",
    "health_package": "a health package",
    "facility_info": "facility information",
    "clinical_query": "a clinical question",
    "general_inquiry": "a general query",
}


def _summary(intent: str, specialty: Optional[str], city: Optional[str], resolution: str) -> str:
    label = _INTENT_LABEL.get(intent, intent.replace("_", " "))
    spec = f" ({specialty.replace('-', ' ')})" if specialty else ""
    where = f" in {city}" if city else ""
    return f"Caller asked about {label}{spec}{where}. Outcome: {resolution}."[:240]


# ── Ollama upgrade (optional, on-device) ─────────────────────────────────────

_OLLAMA_SYSTEM = (
    "You are a call-analytics engine for a hospital customer-support phone line. "
    "Analyse the transcript and reply with ONLY a JSON object with keys: "
    "intent (a short snake_case slug), sentiment (positive|neutral|negative), "
    "sentiment_score (number between -1 and 1), "
    "resolution (resolved|escalated|dropped|failed), "
    "entities (object with any of specialty, city, department, query_type), "
    "flags (array of short strings), summary (one short sentence). "
    "Do not include any text outside the JSON."
)

_VALID_SENTIMENT = {s.value for s in VoiceSentiment}
_VALID_RESOLUTION = {r.value for r in VoiceResolution}


async def _ollama_analysis(transcript: str) -> Optional[dict[str, Any]]:
    """Try the local model; return a normalised dict or None to fall back."""
    model = settings.VOICE_ANALYTICS_MODEL
    if not model:
        return None
    from app.ai.ollama_client import chat_json

    raw = await chat_json(
        _OLLAMA_SYSTEM,
        transcript,
        model=model,
        base_url=settings.OLLAMA_BASE_URL,
        timeout=settings.VOICE_ANALYTICS_TIMEOUT_SECONDS,
    )
    if not raw:
        return None
    # Normalise / validate — keep only fields we trust; invalid enums dropped.
    out: dict[str, Any] = {}
    if isinstance(raw.get("intent"), str):
        out["intent"] = raw["intent"][:60]
    if raw.get("sentiment") in _VALID_SENTIMENT:
        out["sentiment"] = raw["sentiment"]
    if isinstance(raw.get("sentiment_score"), (int, float)):
        out["sentiment_score"] = max(-1.0, min(1.0, float(raw["sentiment_score"])))
    if raw.get("resolution") in _VALID_RESOLUTION:
        out["resolution"] = raw["resolution"]
    if isinstance(raw.get("entities"), dict):
        out["entities"] = raw["entities"]
    if isinstance(raw.get("flags"), list):
        out["flags"] = [str(f)[:40] for f in raw["flags"]][:10]
    if isinstance(raw.get("summary"), str):
        out["summary"] = raw["summary"][:240]
    return out or None


# ── Orchestration ────────────────────────────────────────────────────────────


def _transcript(turns: list) -> tuple[str, str, int, Optional[str]]:
    """Build (caller_text, full_transcript, agent_count, last_caller_text)."""
    caller_parts: list[str] = []
    full_parts: list[str] = []
    agent_count = 0
    last_caller: Optional[str] = None
    for turn in turns:
        role = turn.role
        if role == VoiceTurnRole.caller.value:
            caller_parts.append(turn.text)
            last_caller = turn.text
            full_parts.append(f"Caller: {turn.text}")
        elif role == VoiceTurnRole.agent.value:
            agent_count += 1
            full_parts.append(f"Agent: {turn.text}")
    return "\n".join(caller_parts), "\n".join(full_parts), agent_count, last_caller


async def analyze_call(db: AsyncSession, call_id: UUID) -> Optional[VoiceCallAnalytics]:
    """Analyse one call and fill its analytics row. Idempotent.

    Returns the updated analytics row, or ``None`` if the call/row is missing or
    already processed.
    """
    call = (
        await db.execute(select(VoiceCall).where(VoiceCall.id == call_id))
    ).scalar_one_or_none()
    if call is None:
        return None

    row = (
        await db.execute(
            select(VoiceCallAnalytics).where(VoiceCallAnalytics.call_id == call_id)
        )
    ).scalar_one_or_none()
    if row is None:
        # Defensive: seed one if record_call_end somehow didn't.
        row = VoiceCallAnalytics(call_id=call_id, processing_status=VoiceAnalyticsStatus.pending.value)
        db.add(row)
        await db.flush()
    if row.processing_status == VoiceAnalyticsStatus.done.value:
        return row  # already analysed — idempotent skip

    row.processing_status = VoiceAnalyticsStatus.processing.value
    await db.commit()

    turns = (
        await db.execute(
            select(VoiceCallTurn).where(VoiceCallTurn.call_id == call_id).order_by(VoiceCallTurn.seq)
        )
    ).scalars().all()

    caller_text, full_transcript, agent_count, last_caller = _transcript(list(turns))

    # Rule-based baseline (always), optionally upgraded by the local model.
    result = _rule_based(call, caller_text, agent_count)
    provider = "rules"
    model_used = "rule-based-v1"
    try:
        upgraded = await _ollama_analysis(full_transcript) if full_transcript.strip() else None
    except Exception as exc:  # never let the model break the pipeline
        log.warning("voice_ollama_failed", error=str(exc))
        upgraded = None
    if upgraded:
        result.update(upgraded)  # LLM fields win where present/valid
        provider = "ollama"
        model_used = settings.VOICE_ANALYTICS_MODEL

    # Data-derived flags computed regardless of provider (LLM can't know these).
    flags = list(dict.fromkeys(result.get("flags", [])))  # de-dupe, keep order
    if await _is_repeat_caller(db, call):
        if "repeat_caller" not in flags:
            flags.append("repeat_caller")

    # Persist.
    row.intent = result.get("intent")
    row.intent_confidence = result.get("intent_confidence")
    row.sentiment = result.get("sentiment")
    row.sentiment_score = result.get("sentiment_score")
    row.resolution = result.get("resolution")
    row.entities = result.get("entities") or {}
    row.flags = flags
    row.summary = result.get("summary")
    row.unresolved_query = (
        last_caller if result.get("resolution") in (
            VoiceResolution.escalated.value, VoiceResolution.dropped.value, VoiceResolution.failed.value,
        ) else None
    )
    row.provider = provider
    row.model_used = model_used
    row.processing_status = VoiceAnalyticsStatus.done.value
    row.processed_at = datetime.now(timezone.utc)

    # Reconcile the call's outcome/escalation with the analysed resolution so
    # the dashboard KPIs reflect the post-call truth.
    if row.resolution:
        call.outcome = row.resolution
        if row.resolution == VoiceResolution.escalated.value:
            call.escalated = True

    await db.commit()
    await db.refresh(row)

    log.info(
        "voice_call_analyzed",
        call_sid=call.call_sid, intent=row.intent, sentiment=row.sentiment,
        resolution=row.resolution, provider=provider,
    )
    # Nudge the dashboard to refresh (LiveCallMonitor ignores unknown types).
    await queue_events.publish(
        voice_service.LIVE_CHANNEL,
        {"type": "analytics_ready", "call_sid": call.call_sid, "intent": row.intent},
    )
    return row


async def _is_repeat_caller(db: AsyncSession, call: VoiceCall) -> bool:
    """True when this caller's salted hash appears on more than one call."""
    if not call.caller_hash:
        return False
    n = (
        await db.execute(
            select(func.count()).select_from(VoiceCall).where(VoiceCall.caller_hash == call.caller_hash)
        )
    ).scalar_one()
    return int(n) > 1


async def process_pending(db: AsyncSession, limit: int = 20) -> int:
    """Analyse up to ``limit`` pending calls (the sweeper's unit of work).

    Returns the number of rows processed. Each call is analysed in isolation so
    one failure doesn't abort the batch.
    """
    ids = (
        await db.execute(
            select(VoiceCallAnalytics.call_id)
            .where(VoiceCallAnalytics.processing_status == VoiceAnalyticsStatus.pending.value)
            .limit(limit)
        )
    ).scalars().all()

    processed = 0
    for call_id in ids:
        try:
            await analyze_call(db, call_id)
            processed += 1
        except Exception as exc:  # noqa: BLE001 — keep draining the batch
            log.warning("voice_analyze_failed", call_id=str(call_id), error=str(exc))
            await db.rollback()
    return processed


def schedule_analysis(call_id: UUID) -> None:
    """Fire-and-forget immediate analysis (called from ``record_call_end``).

    Spawns a task with its OWN session — never reuses the request session. Any
    failure is swallowed; the periodic sweeper is the safety net. If there's no
    running loop (e.g. a sync context/test), this is a no-op and the sweeper
    picks the row up instead.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    loop.create_task(_analyze_isolated(call_id))


async def _analyze_isolated(call_id: UUID) -> None:
    from app.database import AsyncSessionLocal

    try:
        async with AsyncSessionLocal() as db:
            await analyze_call(db, call_id)
    except Exception as exc:  # noqa: BLE001
        log.warning("voice_immediate_analyze_failed", call_id=str(call_id), error=str(exc))
