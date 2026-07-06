"""Aria-on-WhatsApp conversational adapter (Phase 4).

Routes an inbound FAQ-shaped WhatsApp message through the *same* compiled
Aria LangGraph (``app/aria/{graph,nodes,retriever,prompts}``) that backs the
web/voice chat widget — same clinical-escalation firewall, same bilingual
EN/HI detection, same DPDP consent gate. This module is the WhatsApp
*formatting* layer on top of that shared brain, not a second brain: it never
re-implements intent classification, retrieval, or the emergency/scope-guard
rules.

Why a DB query decides the 24h session window, not a Redis flag
------------------------------------------------------------------
Meta only allows free-form replies inside the customer-service window opened
by the contact's own most recent inbound message. That fact is already
durably recorded by ``whatsapp_service.record_inbound`` on
``WhatsAppMessage.created_at`` — re-deriving it from a ``func.max`` query is
more honest than maintaining a second, parallel "window open" flag that
could drift from the table that actually defines the window. This function
only ever runs in direct reply to a freshly-recorded inbound message, so the
window is open by construction in the overwhelming common case; the check is
a defensive correctness assertion, not the primary gate — Phase 4 has no
cold-open path (that is Phase 3's template job).

Why conversation history lives in Redis under a new key, not a new table
---------------------------------------------------------------------------
The web Aria graph is stateless by design (no server-side session store, so
DPDP compliance is structural). WhatsApp needs *some* continuity across
turns — a contact does not resend their last 8 messages on every tap — so
this adapter keeps a short-TTL per-``wa_id`` history cache in the existing
Redis (a new key namespace, not new infrastructure, mirroring how Phase 2's
disambiguation-prompt cache and Phase 3's dedupe cache both reuse the same
Redis). ``WHATSAPP_ARIA_SESSION_TTL_SECONDS`` is deliberately shorter than
the 24h Meta window so a reply after a long gap starts a fresh context
instead of resurfacing a stale one, which also bounds how long raw message
text sits in Redis for DPDP retention.

Why consent buttons are single-word, not the no-show flow's bilingual combo
------------------------------------------------------------------------------
``classify_intent_node``'s offline keyword fallback (used in demo mode, and
as the production safety net when the LLM returns an unparseable label)
recognises a consent reply by *exact* lowercased string membership —
``"yes"``/``"no"``/``"haan"``/``"नहीं"`` etc., not substrings. The no-show
flow's bilingual button title (``"Yes / हाँ"``) would fail that exact match
and silently fall through to the wrong intent. So :func:`_consent_buttons`
sends single-word, language-conditional titles (English ``"Yes"``/``"No"``,
Hindi ``"हाँ"``/``"नहीं"``) chosen from the graph's own detected ``language``
for that turn — every one of those four strings is an exact member of the
fallback's tuple.

Why ``voice_response=False`` is always passed explicitly
------------------------------------------------------------
``AriaChatRequest.voice_response`` defaults to ``True`` (the web widget
speaks every reply aloud by default). WhatsApp is text-only; leaving the
default would generate an OpenAI TTS clip on every single turn that nothing
ever plays. This adapter always overrides it.

Why the Front-Desk hand-off does not write its own ``audit_logs`` row
---------------------------------------------------------------------
Every message this adapter sends already gets an automatic audit row from
``whatsapp_service._dispatch`` (outbound) / ``record_inbound`` (inbound) —
the same transport-level coverage every other WhatsApp phase relies on. The
hand-off itself is a routing decision, not a mutation on a domain entity
with its own lifecycle (unlike Phase 3's ``WhatsAppNoShowCheck.status``
transition, which *is* separately audited before its own front-desk
broadcast). No other ``enqueue_notification`` caller in the codebase (HR
licence/credentialing alerts, payroll, leave decisions) pairs the broadcast
with a dedicated audit row either — the ``Notification`` row itself is the
durable record. This keeps Phase 4 consistent with that precedent; Phase 6
(compliance hardening) is where the plan calls for a dedicated
audit-coverage pass, not here.

Doctor lists render as an Interactive List Message, not a text wall
---------------------------------------------------------------------
``aria_service.run_chat`` already grounds its prose answer in current
doctor inventory (it calls the same ``doctor_lookup`` functions internally),
but a markdown table is a poor fit for a phone screen. This adapter
independently re-runs ``extract_search_terms`` / ``find_doctors`` on the
same inbound text — a small, deliberate duplication of what
``aria_service._lookup_doctors_for_message`` does for its own
(markdown-only) purposes — and renders a tap-don't-type List Message
instead of plain text whenever a search hit comes back and the turn was not
an emergency/off-scope escalation.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.aria import doctor_lookup, prompts
from app.config import settings
from app.models.notification import NotificationEventType
from app.models.user import User, UserRole
from app.models.whatsapp_message import WhatsAppDirection, WhatsAppMessage
from app.schemas.aria import AriaChatRequest, AriaHistoryTurn
from app.schemas.whatsapp import WhatsAppInboundMessage
from app.services import (
    aria_service,
    notification_service,
    whatsapp_booking_service,
    whatsapp_identity_service,
    whatsapp_lang_service,
    whatsapp_service,
)

log = structlog.get_logger()

_HISTORY_KEY_PREFIX = "whatsapp_aria_history"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalise a DB datetime to timezone-aware UTC for safe comparison.

    SQLite (dev/tests) returns ``DateTime(timezone=True)`` columns as
    *naive* while Postgres (prod) returns them tz-aware. Stored values are
    UTC in both, so a naive value is simply stamped UTC — the same fix
    ``voice_service`` applies to its own timestamp comparisons.
    """
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _redact(wa_id: str) -> str:
    """Last-4-digits-only form for logs — never log a full WhatsApp number."""
    if not wa_id or len(wa_id) <= 4:
        return "***"
    return f"...{wa_id[-4:]}"


def _wa_hash(wa_id: str) -> str:
    """Stable, opaque digest of a ``wa_id`` — used for cache keys and the
    Aria ``session_id`` so the raw number never has to flow into either."""
    return hashlib.sha256(wa_id.encode()).hexdigest()


def _session_id(wa_id: str) -> str:
    return _wa_hash(wa_id)[:32]


# ── 24h customer-service window ───────────────────────────────────────────


async def _session_window_open(db: AsyncSession, wa_id: str) -> bool:
    """True when ``wa_id`` has messaged us within the last
    ``WHATSAPP_ARIA_SESSION_WINDOW_HOURS`` — see module docstring."""
    last_inbound = _aware(
        (
            await db.execute(
                select(func.max(WhatsAppMessage.created_at)).where(
                    WhatsAppMessage.wa_id == wa_id,
                    WhatsAppMessage.direction == WhatsAppDirection.inbound.value,
                )
            )
        ).scalar_one_or_none()
    )
    if last_inbound is None:
        return False
    cutoff = _now() - timedelta(hours=settings.WHATSAPP_ARIA_SESSION_WINDOW_HOURS)
    return last_inbound >= cutoff


# ── Conversation history (Redis, short TTL) ───────────────────────────────


def _history_key(wa_id: str) -> str:
    return f"{_HISTORY_KEY_PREFIX}:{_wa_hash(wa_id)}"


async def _load_history(redis: Any, wa_id: str) -> list[AriaHistoryTurn]:
    raw = await redis.get(_history_key(wa_id))
    if not raw:
        return []
    try:
        turns = json.loads(raw)
    except ValueError:
        return []
    return [AriaHistoryTurn(**turn) for turn in turns]


async def _save_history(redis: Any, wa_id: str, history: list[AriaHistoryTurn]) -> None:
    trimmed = history[-settings.WHATSAPP_ARIA_MAX_HISTORY_TURNS :]
    payload = json.dumps([turn.model_dump() for turn in trimmed])
    await redis.setex(_history_key(wa_id), settings.WHATSAPP_ARIA_SESSION_TTL_SECONDS, payload)


# ── Structured-choice formatting ──────────────────────────────────────────


def _consent_buttons(language: str) -> list[dict[str, str]]:
    """Single-word, exact-fallback-safe consent buttons — see module docstring."""
    if language == "hi":
        return [{"id": "consent_yes", "title": "हाँ"}, {"id": "consent_no", "title": "नहीं"}]
    return [{"id": "consent_yes", "title": "Yes"}, {"id": "consent_no", "title": "No"}]


def _is_consent_prompt(reply_text: str, language: str) -> bool:
    """True iff the graph's reply *is* the canned DPDP consent prompt.

    ``consent_node`` returns this one fixed string per language regardless
    of which intent triggered it, so an exact match is fully reliable.
    """
    return reply_text.strip() == prompts.template(prompts.CONSENT_TEMPLATES, language).strip()


# ── Markdown → WhatsApp text formatting ───────────────────────────────────


_MD_BOLD = re.compile(r"\*\*(.+?)\*\*")
_MD_BOLD_ALT = re.compile(r"__(.+?)__")
_MD_HEADER = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
_MD_BULLET = re.compile(r"^(\s*)[-*]\s+")


def _to_whatsapp_markdown(text: str) -> str:
    """Down-convert the graph's markdown reply to WhatsApp's own syntax.

    WhatsApp renders only ``*bold*`` / ``_italic_`` / ``~strike~`` — so any
    other markdown the model emits would show up literally on a phone. Convert
    the common cases so info answers stay presentable, not raw:
      * ``**x**`` / ``__x__`` → ``*x*`` (WhatsApp bold is a single asterisk),
      * ``## Heading`` → ``*Heading*``,
      * ``- ``/``* `` list markers → ``• ``.
    """
    lines: list[str] = []
    for line in (text or "").split("\n"):
        header = _MD_HEADER.match(line)
        if header:
            title = header.group(1).strip()
            lines.append(f"*{title}*" if title else "")
        else:
            lines.append(_MD_BULLET.sub(lambda m: f"{m.group(1)}• ", line))
    out = "\n".join(lines)
    out = _MD_BOLD.sub(r"*\1*", out)
    out = _MD_BOLD_ALT.sub(r"*\1*", out)
    return out


# ── Greeting short-circuit ────────────────────────────────────────────────


# Whole-message greetings (romanised + Devanagari). A bare greeting gets the
# fixed branded ``prompts.GREETINGS`` reply — consistent for every customer and
# zero-LLM. "hi, i need a doctor" is NOT a greeting and still goes to Aria.
_GREETING_TERMS: frozenset[str] = frozenset({
    "hi", "hii", "hiii", "hey", "helo", "hello", "hlo", "hallo", "hola", "yo",
    "namaste", "namastey", "namaskar", "namaskaram", "pranam", "ram ram",
    "gm", "good morning", "good afternoon", "good evening", "gud morning",
    "नमस्ते", "नमस्कार", "प्रणाम", "राम राम",
})
_GREETING_STARTERS: frozenset[str] = frozenset({
    "hi", "hii", "hey", "hello", "helo", "namaste", "namaskar", "hola", "नमस्ते", "नमस्कार",
})


# Fixed, brand-named WhatsApp welcome — one message for every customer, zero-LLM.
# Kept separate from ``prompts.GREETINGS`` (which is also spoken by voice/TTS,
# where the emoji + phone number would read badly). ``*...*`` = WhatsApp bold.
# Greeting design follows the same message system as the booking flow's
# ``_COPY`` (see ``whatsapp_booking_service``): bold title line, a short
# tap-ready capability menu (• lines mirror the exact keywords the booking
# triggers listen for), one question, one support footer. The menu wording is
# deliberately identical in both variants — repeat-visit users should see the
# same anchors every single time.
_WHATSAPP_GREETING: dict[str, str] = {
    "en": (
        "👋 *Hi! I'm Aria* — your virtual assistant from *Regency Healthcare*.\n\n"
        "Here's what I can do for you:\n"
        "• 📅 *Book appointment* — OPD or video consult\n"
        "• 👨‍⚕️ *Find a doctor* — by specialty or city\n"
        "• 🏥 *Hospital info* — timings, locations, services\n\n"
        "How can I help you today?\n\n"
        "📞 Customer support: 92 2805 2805"
    ),
    "hi": (
        "👋 *नमस्ते! मैं Aria हूँ* — *Regency Healthcare* की वर्चुअल सहायक।\n\n"
        "मैं आपके लिए यह कर सकती हूँ:\n"
        "• 📅 *अपॉइंटमेंट बुक* — OPD या वीडियो परामर्श\n"
        "• 👨‍⚕️ *डॉक्टर खोजें* — विभाग या शहर से\n"
        "• 🏥 *अस्पताल की जानकारी* — समय, पता, सेवाएँ\n\n"
        "आज मैं आपकी कैसे मदद करूँ?\n\n"
        "📞 कस्टमर सपोर्ट: 92 2805 2805"
    ),
}

# Recognised-patient variant: the number is linked to a Patient (Phase 2), so
# the welcome greets them by name and the menu gains the manage actions their
# link makes possible. Still zero-LLM and fixed per language — only the
# ``{name}`` slot varies.
_WHATSAPP_GREETING_KNOWN: dict[str, str] = {
    "en": (
        "👋 *Hi {name}!* Welcome back to *Regency Healthcare* — I'm Aria, "
        "your virtual assistant.\n\n"
        "Here's what I can do for you:\n"
        "• 📅 *Book appointment* — OPD or video consult\n"
        "• 🔁 *Reschedule* / ❌ *Cancel appointment*\n"
        "• 👨‍⚕️ *Find a doctor* — by specialty or city\n"
        "• 🏥 *Hospital info* — timings, locations, services\n\n"
        "How can I help you today?\n\n"
        "📞 Customer support: 92 2805 2805"
    ),
    "hi": (
        "👋 *नमस्ते {name}!* *Regency Healthcare* में आपका फिर से स्वागत है — "
        "मैं Aria हूँ, आपकी वर्चुअल सहायक।\n\n"
        "मैं आपके लिए यह कर सकती हूँ:\n"
        "• 📅 *अपॉइंटमेंट बुक* — OPD या वीडियो परामर्श\n"
        "• 🔁 *समय बदलें* / ❌ *अपॉइंटमेंट रद्द करें*\n"
        "• 👨‍⚕️ *डॉक्टर खोजें* — विभाग या शहर से\n"
        "• 🏥 *अस्पताल की जानकारी* — समय, पता, सेवाएँ\n\n"
        "आज मैं आपकी कैसे मदद करूँ?\n\n"
        "📞 कस्टमर सपोर्ट: 92 2805 2805"
    ),
}

# Appended to the recognised-patient greeting when they have a visit coming up.
_NEXT_APPT_LINE: dict[str, str] = {
    "en": "\n\n📅 *Your next appointment*\n🗓️ {details}",
    "hi": "\n\n📅 *आपकी अगली अपॉइंटमेंट*\n🗓️ {details}",
}


def _first_name(full_name: Optional[str]) -> Optional[str]:
    """First name for a friendly address, or ``None`` when unusable.

    Auto-created guest records carry the ``"Patient 1234"`` placeholder —
    greeting someone as "Hi Patient!" is worse than the generic welcome, so
    placeholders resolve to ``None``.
    """
    name = (full_name or "").strip()
    if not name or name.startswith("Patient "):
        return None
    return name.split()[0][:40]


def _is_greeting(text: str) -> bool:
    """True only when the whole message is a bare greeting.

    Strips punctuation only (not ``[^\\w\\s]``, which would drop Devanagari
    combining marks and mangle "नमस्ते" into a non-match).
    """
    normalised = re.sub(r"""[.!?,;:'"“”()\[\]{}<>\-—…*_/\\|~`]+""", " ", (text or "").lower())
    normalised = re.sub(r"\s+", " ", normalised).strip()
    if not normalised:
        return False
    if normalised in _GREETING_TERMS:
        return True
    words = normalised.split()
    return len(words) <= 2 and words[0] in _GREETING_STARTERS


async def _doctor_list_rows(db: AsyncSession, text: str) -> Optional[list[dict[str, str]]]:
    """Re-derive any doctor-search hit for ``text`` as List Message rows.

    Returns ``None`` when the message isn't a doctor search (mirrors
    ``aria_service._lookup_doctors_for_message``'s own gating). Row ids are
    ``bk:doc:<doctor_id>`` so a tap is a live booking action — the
    ``whatsapp_booking_service`` claims the reply (Phase 7) and jumps straight
    to the date step. Uses ``search_doctors_for_aria`` (not ``find_doctors``)
    because it is the projection that carries the doctor ``id`` the tap needs.
    """
    hints = doctor_lookup.extract_search_terms(text)
    if not hints:
        return None
    docs = await aria_service.search_doctors_for_aria(
        db, specialty=hints.get("specialty"), city=hints.get("city"), query=None, limit=10
    )
    if not docs:
        return None
    return [
        {
            "id": f"bk:doc:{d.id}",
            "title": d.full_name[:24],
            "description": f"{d.specialty} • ₹{d.consultation_fee} • {d.rating}★"[:72],
        }
        for d in docs
    ]


# ── Front-Desk hand-off ────────────────────────────────────────────────────


async def _patient_label(db: AsyncSession, wa_id: str) -> str:
    patient = await whatsapp_identity_service.linked_patient(db, wa_id)
    if patient is None:
        return "An unregistered WhatsApp contact"
    return patient.full_name or "A patient"


async def _next_appointment_line(db: AsyncSession, patient_id, lang: str) -> str:
    """"Your next appointment: …" greeting suffix, or ``""`` when none.

    Looks up by ``patient_id`` (the Phase 2 link), not by phone — the linked
    patient may have booked through the portal under their bare 10-digit
    mobile, which a ``wa_id``-keyed phone lookup would miss. Best-effort: a
    lookup failure only drops the personalised line, never the greeting.
    """
    from datetime import date as date_cls

    from app.models.appointment import Appointment, AppointmentStatus
    from app.models.doctor import Doctor

    try:
        row = (
            await db.execute(
                select(Appointment, Doctor)
                .join(Doctor, Appointment.doctor_id == Doctor.id)
                .where(
                    Appointment.patient_id == patient_id,
                    Appointment.status.in_(
                        [AppointmentStatus.confirmed, AppointmentStatus.waiting]
                    ),
                    Appointment.appointment_date >= date_cls.today(),
                )
                .order_by(
                    Appointment.appointment_date.asc(), Appointment.appointment_time.asc()
                )
                .limit(1)
            )
        ).first()
    except Exception as exc:
        log.warning("whatsapp_next_appt_lookup_failed", error=str(exc))
        return ""
    if row is None:
        return ""
    appt, doctor = row
    details = (
        f"{doctor.full_name} — {appt.appointment_date.isoformat()} "
        f"{appt.appointment_time.strftime('%H:%M')}"
    )
    return _NEXT_APPT_LINE.get(lang, _NEXT_APPT_LINE["en"]).format(details=details)


async def _notify_front_desk(db: AsyncSession, wa_id: str, message_text: str) -> None:
    """Broadcast an in-app alert to every front-desk user (add-without-commit).

    Same no-``hospital_id``-scoping trade-off as the Phase 3 no-show
    broadcast (see ``whatsapp_noshow_service._notify_front_desk``): there is
    no per-hospital column on ``User`` to scope by.
    """
    label = await _patient_label(db, wa_id)
    snippet = message_text.strip()[:200]
    staff = (await db.execute(select(User).where(User.role == UserRole.front_desk))).scalars().all()
    for user in staff:
        notification_service.enqueue_notification(
            db,
            user_id=user.id,
            event_type=NotificationEventType.whatsapp_aria_handoff.value,
            title_en="Aria handed off a WhatsApp chat",
            title_hi="Aria ने एक WhatsApp चैट ट्रांसफर की",
            message_en=f'{label} on WhatsApp needs attention: "{snippet}"',
            message_hi=f'{label} को WhatsApp पर ध्यान देने की आवश्यकता है: "{snippet}"',
            action_url="/frontdesk",
            metadata={"wa_id_suffix": _redact(wa_id)},
        )


# ── Entry point ────────────────────────────────────────────────────────────


async def handle_inbound_chat(
    db: AsyncSession, redis: Any, message: WhatsAppInboundMessage,
    contact_name: Optional[str] = None,
) -> bool:
    """Answer one inbound WhatsApp FAQ turn through the shared Aria graph.

    Returns ``True`` once a reply (or a silent window-closed no-op) has been
    attempted. Callers in the router dispatch loop should only reach this
    after ``whatsapp_identity_service.handle_inbound_identity``,
    ``whatsapp_noshow_service.handle_inbound_reply``, and
    ``whatsapp_booking_service.handle_inbound_booking`` have all declined the
    message — this function never checks for that itself, the same
    division of responsibility those siblings already use.

    ``contact_name`` (the sender's WhatsApp display name) is forwarded to the
    booking flow when an appointment intent hands off, so the patient name is
    pre-filled with zero typing.
    """
    wa_id = message.from_
    text = message.extract_text()
    if not text:
        return False  # nothing Aria can answer (image/location/unsupported type)

    if not await _session_window_open(db, wa_id):
        log.warning("whatsapp_aria_session_window_closed", wa_id_suffix=_redact(wa_id))
        return False

    # Per-conversation language: detected once on first contact, persisted, and
    # locked so Aria answers in it every turn (incl. Hinglish → Hindi) until the
    # patient asks to switch.
    lang = await whatsapp_lang_service.resolve(redis, wa_id, text)

    # The wa_id is the channel's unique identity anchor (Phase 2 link) — one
    # resolve per turn personalises the greeting and lets the LLM address the
    # patient by name. ``None`` for unlinked contacts keeps every path generic.
    patient = await whatsapp_identity_service.linked_patient(db, wa_id)
    first_name = _first_name(patient.full_name) if patient is not None else None

    # Pure greeting → one fixed, brand-named message, zero-LLM (no per-turn
    # generation variance). A linked patient gets the recognised variant —
    # greeted by name, plus their next upcoming visit when one exists.
    # Anything more than a bare "hi"/"namaste" still goes to Aria below.
    if _is_greeting(text):
        if first_name:
            greeting = _WHATSAPP_GREETING_KNOWN.get(
                lang, _WHATSAPP_GREETING_KNOWN["en"]
            ).format(name=first_name)
            greeting += await _next_appointment_line(db, patient.id, lang)
        else:
            greeting = _WHATSAPP_GREETING.get(lang, _WHATSAPP_GREETING["en"])
        history = await _load_history(redis, wa_id)
        history.append(AriaHistoryTurn(role="user", content=text[:2000]))
        history.append(AriaHistoryTurn(role="assistant", content=greeting[:2000]))
        await _save_history(redis, wa_id, history)
        await whatsapp_service.send_text(db, wa_id, greeting)
        return True

    history = await _load_history(redis, wa_id)
    request = AriaChatRequest(
        message=text[:500],
        session_id=_session_id(wa_id),
        language=lang,
        language_locked=True,
        channel="whatsapp",  # → phone-friendly formatting for info answers
        voice_response=False,
        consent_given=False,
        # First name only — the minimum PII that lets replies address the
        # patient personally (DPDP data-minimisation, same discipline as
        # the redacted wa_id logging).
        customer_name=first_name,
        conversation_history=history[-settings.WHATSAPP_ARIA_MAX_HISTORY_TURNS :],
    )
    result = await aria_service.run_chat(request)

    # Appointment intent → hand off to the button-based booking flow (Phase 7)
    # instead of a free-text answer. Subsequent taps arrive as ``bk:*``
    # interactive replies the router routes straight to the booking service, so
    # Aria steps aside here. (No active booking session can exist yet — the
    # booking stage runs before Aria and would have claimed the message.)
    if result.intent == "appointment":
        history.append(AriaHistoryTurn(role="user", content=text[:2000]))
        await _save_history(redis, wa_id, history)
        # The graph's single "appointment" label covers book, cancel AND
        # reschedule — split on the verb so "I want to cancel" / "can we
        # postpone it" start the right manage picker, not a fresh booking.
        # (Explicit "cancel/reschedule my appointment" texts never reach
        # here — the booking stage's keyword gates claim them first.)
        if whatsapp_booking_service.wants_cancellation(text):
            await whatsapp_booking_service.start_cancellation(db, redis, message)
        elif whatsapp_booking_service.wants_reschedule(text):
            await whatsapp_booking_service.start_reschedule(db, redis, message)
        else:
            await whatsapp_booking_service.start_booking(db, redis, message, contact_name)
        return True

    reply_text = _to_whatsapp_markdown(result.response[: settings.WHATSAPP_ARIA_MAX_REPLY_CHARS])

    history.append(AriaHistoryTurn(role="user", content=text[:2000]))
    history.append(AriaHistoryTurn(role="assistant", content=reply_text[:2000]))
    await _save_history(redis, wa_id, history)

    if _is_consent_prompt(reply_text, result.language):
        await whatsapp_service.send_interactive_buttons(
            db, wa_id, body_text=reply_text, buttons=_consent_buttons(result.language)
        )
    else:
        rows = None
        if result.intent not in ("emergency", "off_scope"):
            rows = await _doctor_list_rows(db, text)
        if rows:
            await whatsapp_service.send_interactive_list(
                db,
                wa_id,
                body_text=reply_text,
                button_text="डॉक्टर देखें" if result.language == "hi" else "View doctors",
                rows=rows,
                section_title="उपलब्ध डॉक्टर" if result.language == "hi" else "Available doctors",
            )
        else:
            await whatsapp_service.send_text(db, wa_id, reply_text)

    if result.requires_handoff:
        await _notify_front_desk(db, wa_id, text)
        await db.commit()
        log.info("whatsapp_aria_handoff", wa_id_suffix=_redact(wa_id), intent=result.intent)

    return True
