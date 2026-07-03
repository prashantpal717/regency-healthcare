"""Button-driven appointment booking on WhatsApp (Aria-on-WhatsApp Phase 7).

A zero-typing, tap-only booking flow layered on top of the existing in-chat
booking facade (``aria_service.search_doctors_for_aria`` →
``list_available_dates_for_aria`` → ``list_slots_for_aria`` → ``book_via_aria``)
that already powers the web/voice channels. WhatsApp only adds the transport:
Meta Interactive List / Reply-Button messages for each pick, plus a Redis-backed
session that remembers where the patient is in the flow.

Flow (each arrow is one tap)::

    [specialty] → [city] → [doctor] → [date] → [slot] → [Confirm ✅] → booked

Entry points (both button-based):
  * Tapping a doctor in any Aria doctor-search list (row id ``bk:doc:<id>``)
    jumps straight to the date step — specialty/city/doctor already known.
  * A "book appointment" message with no doctor starts at the specialty step.

Ownership: this service claims every inbound whose interactive reply id is
namespaced ``bk:`` and every inbound arriving while a booking session is live,
so the webhook router hands it the message *before* Aria's free-text adapter.
Consent + the actual DB write are delegated to ``book_via_aria`` (DPDP gate +
guest-patient find/create + transactional ``appointment_service.book_appointment``);
the explicit **Confirm** tap is the human-in-the-loop authorisation moment.

Transport-only beyond that: never raises to the router (its per-message
try/except is the backstop), and every interactive send needs Meta's 24h
window — always open here since each step is a direct reply to a tap.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.patient import Patient
from app.models.specialty import Specialty
from app.models.whatsapp_link import WhatsAppLink
from app.schemas.aria import AriaBookingRequest
from app.schemas.whatsapp import WhatsAppInboundMessage
from app.services import (
    aria_service,
    opd_booking_service,
    whatsapp_lang_service,
    whatsapp_service,
)

log = structlog.get_logger()


# ── Session storage (Redis) ────────────────────────────────────────────────

_BOOKING_KEY_PREFIX = "whatsapp_booking"
# Reuse the identity-disambiguation TTL — same "a stateful WhatsApp prompt
# that should not linger forever" lifetime (≈1h).
_SESSION_TTL_SECONDS = settings.WHATSAPP_DISAMBIG_PROMPT_TTL_SECONDS

# Every interactive id this flow owns is namespaced so the router can route a
# tap to booking without guessing. ``bk:<kind>:<value>``.
_ID_PREFIX = "bk:"

# Flow steps (stored in the session's ``step`` field).
STEP_SPECIALTY = "choosing_specialty"
STEP_CITY = "choosing_city"
STEP_DOCTOR = "choosing_doctor"
STEP_TYPE = "choosing_type"
STEP_OPD_SESSION = "choosing_opd_session"  # OPD = token queue (first-come)
STEP_DATE = "choosing_date"
STEP_SLOT = "choosing_slot"
STEP_CONFIRM = "confirming"

_CITIES = ["Kanpur", "Lucknow", "Gorakhpur", "Kannauj"]
_DEFAULT_COMPLAINT = "Consultation via WhatsApp"
_MAX_STRAYS = 2  # after this many non-tap replies, hand back to Aria


# ── Bilingual copy (mirror prompts.py: one dict per language) ───────────────

_COPY: dict[str, dict[str, str]] = {
    "en": {
        "specialty_prompt": "Let's book your appointment. Which department do you need?",
        "specialty_button": "Choose department",
        "specialty_section": "Departments",
        "city_prompt": "Which city would you like to visit?",
        "city_button": "Choose city",
        "city_section": "Regency cities",
        "doctor_prompt": "Here are the available doctors. Pick one to continue:",
        "doctor_button": "Choose doctor",
        "doctor_section": "Doctors",
        "type_prompt": "How would you like to consult the doctor?",
        "type_opd_btn": "Hospital (OPD)",
        "type_tele_btn": "Video consult",
        "type_opd_label": "OPD — hospital visit",
        "type_tele_label": "Tele-consultation (video)",
        "opd_session_prompt": "OPD runs on a first-come token queue. Pick a session:",
        "opd_session_button": "Choose session",
        "opd_session_section": "OPD sessions",
        "no_opd_sessions": "No open OPD sessions for that doctor in the next 2 weeks. Try a video consult, or call 92 2805 2805.",
        "date_prompt": "Great choice. Which day works for you?",
        "date_button": "Choose date",
        "date_section": "Available days",
        "slot_prompt": "Please pick a time slot:",
        "slot_button": "Choose time",
        "slot_section": "Available times",
        "confirm_btn": "Confirm ✅",
        "cancel_btn": "Cancel",
        "cancelled": "No problem — I've cancelled that. Message me anytime to book again. 😊",
        "no_doctors": "Sorry, I couldn't find a doctor for that just now. Please try another department/city or call 92 2805 2805.",
        "no_dates": "That doctor has no open days in the next two weeks. Please pick another doctor, or call 92 2805 2805.",
        "no_slots": "No free times left on that day. Please pick another day.",
        "stray": "Please tap one of the options above to continue, or tap Cancel to stop.",
        "expired": "Your booking session timed out. Just message me \"book appointment\" to start again.",
    },
    "hi": {
        "specialty_prompt": "चलिए आपका अपॉइंटमेंट बुक करते हैं। आपको कौन-सा विभाग चाहिए?",
        "specialty_button": "विभाग चुनें",
        "specialty_section": "विभाग",
        "city_prompt": "आप किस शहर में दिखाना चाहेंगे?",
        "city_button": "शहर चुनें",
        "city_section": "Regency शहर",
        "doctor_prompt": "ये उपलब्ध डॉक्टर हैं। आगे बढ़ने के लिए किसी एक को चुनें:",
        "doctor_button": "डॉक्टर चुनें",
        "doctor_section": "डॉक्टर",
        "type_prompt": "आप डॉक्टर से कैसे परामर्श करना चाहेंगे?",
        "type_opd_btn": "अस्पताल (OPD)",
        "type_tele_btn": "वीडियो परामर्श",
        "type_opd_label": "OPD — अस्पताल में",
        "type_tele_label": "टेली-परामर्श (वीडियो)",
        "opd_session_prompt": "OPD में पहले-आओ-पहले-पाओ टोकन मिलता है। एक सत्र चुनें:",
        "opd_session_button": "सत्र चुनें",
        "opd_session_section": "OPD सत्र",
        "no_opd_sessions": "अगले 2 हफ़्तों में उस डॉक्टर का कोई खुला OPD सत्र नहीं है। वीडियो परामर्श आज़माएँ, या 92 2805 2805 पर कॉल करें।",
        "date_prompt": "बढ़िया। आपके लिए कौन-सा दिन ठीक रहेगा?",
        "date_button": "दिन चुनें",
        "date_section": "उपलब्ध दिन",
        "slot_prompt": "कृपया एक समय चुनें:",
        "slot_button": "समय चुनें",
        "slot_section": "उपलब्ध समय",
        "confirm_btn": "पुष्टि करें ✅",
        "cancel_btn": "रद्द करें",
        "cancelled": "कोई बात नहीं — मैंने इसे रद्द कर दिया है। दोबारा बुक करने के लिए कभी भी संदेश भेजें। 😊",
        "no_doctors": "क्षमा करें, अभी उसके लिए डॉक्टर नहीं मिला। कृपया दूसरा विभाग/शहर आज़माएँ या 92 2805 2805 पर कॉल करें।",
        "no_dates": "उस डॉक्टर के पास अगले दो हफ़्तों में कोई खाली दिन नहीं है। कृपया दूसरा डॉक्टर चुनें, या 92 2805 2805 पर कॉल करें।",
        "no_slots": "उस दिन कोई खाली समय नहीं बचा। कृपया दूसरा दिन चुनें।",
        "stray": "जारी रखने के लिए कृपया ऊपर दिए विकल्पों में से एक चुनें, या रद्द करने के लिए Cancel दबाएँ।",
        "expired": "आपका बुकिंग सत्र समाप्त हो गया। दोबारा शुरू करने के लिए बस \"book appointment\" संदेश भेजें।",
    },
}


def _t(lang: str, key: str) -> str:
    """Copy lookup with English fallback (mirrors ``prompts.template``)."""
    return _COPY.get(lang, _COPY["en"]).get(key, _COPY["en"][key])


# ── Small local helpers (kept here so the service is self-contained) ────────


def _wa_hash(wa_id: str) -> str:
    """Opaque digest of a wa_id — the raw number never becomes a cache key."""
    return hashlib.sha256(wa_id.encode()).hexdigest()


def _redact(wa_id: str) -> str:
    """Last-4-only form for logs — never log a full WhatsApp number."""
    return "***" if not wa_id or len(wa_id) <= 4 else f"...{wa_id[-4:]}"


def _skey(wa_id: str) -> str:
    return f"{_BOOKING_KEY_PREFIX}:{_wa_hash(wa_id)}"


async def _load_session(redis: Any, wa_id: str) -> Optional[dict]:
    raw = await redis.get(_skey(wa_id))
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


async def _save_session(redis: Any, wa_id: str, data: dict) -> None:
    await redis.setex(_skey(wa_id), _SESSION_TTL_SECONDS, json.dumps(data))


async def _clear_session(redis: Any, wa_id: str) -> None:
    await redis.delete(_skey(wa_id))


def _reply_id(message: WhatsAppInboundMessage) -> str:
    """Return the tapped interactive reply id (list_reply / button_reply)."""
    inter = message.interactive
    if inter is not None:
        reply = inter.button_reply or inter.list_reply
        if reply is not None and reply.id:
            return reply.id
    return ""


def _is_booking_trigger(message: WhatsAppInboundMessage) -> bool:
    """Cheap keyword gate for a cold "book appointment" start (no session).

    Deliberately narrow — ``"book"`` is a strong booking verb, and we require a
    verb for ``"appointment"`` so "OPD/appointment timings" info questions fall
    through to Aria instead of hijacking into the booking flow.
    """
    t = (message.extract_text() or "").lower()
    if not t:
        return False
    if "book" in t or "बुक" in t:
        return True
    if ("appointment" in t or "अपॉइंटमेंट" in t) and any(
        v in t for v in ("want", "need", "make", "schedule", "get", "fix", "चाहिए", "लेना")
    ):
        return True
    return False


# ── DB lookups ──────────────────────────────────────────────────────────────


async def _top_specialties(db: AsyncSession, limit: int = 9) -> list[Specialty]:
    """Specialties that have at least one active doctor, by sort order."""
    active_spec_ids = select(Doctor.specialty_id).where(Doctor.is_active.is_(True))
    rows = (
        await db.execute(
            select(Specialty)
            .where(Specialty.id.in_(active_spec_ids))
            .order_by(Specialty.sort_order.asc(), Specialty.name_en.asc())
            .limit(limit)
        )
    ).scalars().all()
    return list(rows)


async def _load_doctor(db: AsyncSession, doctor_id: UUID) -> Optional[dict]:
    """Name / specialty / city / fee for one doctor — for the session + summary."""
    row = (
        await db.execute(
            select(Doctor, Specialty, Hospital)
            .join(Specialty, Specialty.id == Doctor.specialty_id)
            .join(Hospital, Hospital.id == Doctor.hospital_id)
            .where(Doctor.id == doctor_id)
        )
    ).first()
    if row is None:
        return None
    doc, spec, hosp = row
    return {
        "doctor_id": str(doc.id),
        "doctor_name": doc.full_name,
        "specialty": spec.name_en,
        "city": hosp.city,
        "hospital": hosp.name_en,
        "fee": int(doc.consultation_fee_inr or 0),
    }


async def _resolve_patient_name(db: AsyncSession, wa_id: str, contact_name: Optional[str]) -> str:
    """Zero-typing name: linked patient → WhatsApp profile name → default."""
    link = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.wa_id == wa_id))
    ).scalars().first()
    if link is not None:
        patient = await db.get(Patient, link.patient_id)
        # The placeholder "Patient 1234" auto-name isn't worth using.
        if patient and patient.full_name and not patient.full_name.startswith("Patient "):
            return patient.full_name[:120]
    if contact_name and len(contact_name.strip()) >= 2:
        return contact_name.strip()[:120]
    return "WhatsApp Patient"


# ── Step senders (build + transport one interactive message) ────────────────


async def _send_specialty_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    specs = await _top_specialties(db)
    if not specs:
        await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "no_doctors"))
        await _clear_session(redis, wa_id)
        return
    lang = session["lang"]
    rows = [
        {"id": f"{_ID_PREFIX}spec:{s.slug}", "title": (s.name_hi if lang == "hi" else s.name_en)[:24]}
        for s in specs
    ]
    session["step"] = STEP_SPECIALTY
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "specialty_prompt"),
        button_text=_t(lang, "specialty_button"),
        rows=rows,
        section_title=_t(lang, "specialty_section"),
    )


async def _send_city_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    rows = [{"id": f"{_ID_PREFIX}city:{c}", "title": c} for c in _CITIES]
    session["step"] = STEP_CITY
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "city_prompt"),
        button_text=_t(lang, "city_button"),
        rows=rows,
        section_title=_t(lang, "city_section"),
    )


async def _send_doctor_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    docs = await aria_service.search_doctors_for_aria(
        db, specialty=session.get("specialty_slug"), city=session.get("city"), query=None, limit=10
    )
    if not docs:
        await whatsapp_service.send_text(db, wa_id, _t(lang, "no_doctors"))
        await _clear_session(redis, wa_id)
        return
    rows = [
        {
            "id": f"{_ID_PREFIX}doc:{d.id}",
            "title": d.full_name[:24],
            "description": f"{d.specialty} • ₹{d.consultation_fee} • {d.rating}★"[:72],
        }
        for d in docs
    ]
    session["step"] = STEP_DOCTOR
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "doctor_prompt"),
        button_text=_t(lang, "doctor_button"),
        rows=rows,
        section_title=_t(lang, "doctor_section"),
    )


async def _send_type_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """Ask OPD (hospital visit) vs tele-consultation — both flows exist in the
    system and use the same slots; this only stamps the appointment mode."""
    lang = session["lang"]
    session["step"] = STEP_TYPE
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_buttons(
        db, wa_id,
        body_text=_t(lang, "type_prompt"),
        buttons=[
            {"id": f"{_ID_PREFIX}type:opd", "title": _t(lang, "type_opd_btn")[:20]},
            {"id": f"{_ID_PREFIX}type:teleconsult", "title": _t(lang, "type_tele_btn")[:20]},
        ],
    )


async def _send_opd_session_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """OPD = first-come token queue: pick an OpdSession (day + time block), not a
    fixed slot. A token is issued on Confirm via ``book_opd_token``."""
    from datetime import date as date_cls, timedelta

    lang = session["lang"]
    today = date_cls.today()
    data = await opd_booking_service.list_doctor_sessions(
        UUID(session["doctor_id"]), today, today + timedelta(days=14), db
    )
    sessions = [s for s in data.get("opd_sessions", []) if not s.get("is_full") and s.get("tokens_remaining", 0) > 0]
    if not sessions:
        await whatsapp_service.send_text(db, wa_id, _t(lang, "no_opd_sessions"))
        await _clear_session(redis, wa_id)
        return
    rows = [
        {
            "id": f"{_ID_PREFIX}opdsess:{s['id']}",
            "title": f"{s['weekday']} {s['session_date'][5:]} {s['start_time']}"[:24],
            "description": (
                f"{s['tokens_remaining']} tokens left · {s['start_time']}–{s['end_time']}"
                if lang == "en"
                else f"{s['tokens_remaining']} टोकन शेष · {s['start_time']}–{s['end_time']}"
            )[:72],
        }
        for s in sessions[:10]
    ]
    session["step"] = STEP_OPD_SESSION
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "opd_session_prompt"),
        button_text=_t(lang, "opd_session_button"),
        rows=rows,
        section_title=_t(lang, "opd_session_section"),
    )


async def _send_date_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    dates = await aria_service.list_available_dates_for_aria(db, UUID(session["doctor_id"]))
    if not dates:
        await whatsapp_service.send_text(db, wa_id, _t(lang, "no_dates"))
        await _clear_session(redis, wa_id)
        return
    rows = [
        {
            "id": f"{_ID_PREFIX}date:{d['date']}",
            "title": f"{d['weekday']} {d['date'][5:]}"[:24],
            "description": (f"{d['slot_count']} slots" if lang == "en" else f"{d['slot_count']} समय")[:72],
        }
        for d in dates[:10]
    ]
    session["step"] = STEP_DATE
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "date_prompt"),
        button_text=_t(lang, "date_button"),
        rows=rows,
        section_title=_t(lang, "date_section"),
    )


async def _send_slot_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    from datetime import date as date_cls

    slots = await aria_service.list_slots_for_aria(
        db, UUID(session["doctor_id"]), date_cls.fromisoformat(session["date"])
    )
    if not slots:
        await whatsapp_service.send_text(db, wa_id, _t(lang, "no_slots"))
        await _send_date_picker(db, redis, wa_id, session)
        return
    rows = [
        {"id": f"{_ID_PREFIX}slot:{s.id}", "title": f"{s.start_time}–{s.end_time}"[:24]}
        for s in slots[:10]
    ]
    session["step"] = STEP_SLOT
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "slot_prompt"),
        button_text=_t(lang, "slot_button"),
        rows=rows,
        section_title=_t(lang, "slot_section"),
    )


async def _send_confirm(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    is_opd = session.get("appt_type") == "opd"
    mode = _t(lang, "type_opd_label" if is_opd else "type_tele_label")
    # OPD shows the session block + a token note (no fixed time); tele shows the
    # chosen date + slot time.
    if is_opd:
        schedule = (
            f"🎟️ {'टोकन (पहले-आओ-पहले-पाओ)' if lang == 'hi' else 'Token (first-come, first-served)'}\n"
            f"📅 {session.get('opd_session_label', '')}"
        )
    else:
        schedule = f"📅 {session['date']}\n🕐 {session['slot_label']}"

    if lang == "hi":
        body = (
            f"कृपया अपने अपॉइंटमेंट की पुष्टि करें:\n\n"
            f"👨‍⚕️ {session['doctor_name']}\n"
            f"🏥 {session.get('hospital', '')} ({session.get('city', '')})\n"
            f"🩺 {mode}\n"
            f"{schedule}\n"
            f"💰 ₹{session.get('fee', 0)}\n\n"
            f"पुष्टि करने पर आप इस अपॉइंटमेंट के लिए अपनी जानकारी साझा करने हेतु सहमति देते हैं "
            f"(DPDP Act 2023 — केवल इसी उद्देश्य के लिए)।"
        )
    else:
        body = (
            f"Please confirm your appointment:\n\n"
            f"👨‍⚕️ {session['doctor_name']}\n"
            f"🏥 {session.get('hospital', '')} ({session.get('city', '')})\n"
            f"🩺 {mode}\n"
            f"{schedule}\n"
            f"💰 ₹{session.get('fee', 0)}\n\n"
            f"By tapping Confirm you agree to share your details to book this "
            f"appointment (DPDP Act 2023 — used only for this purpose)."
        )
    session["step"] = STEP_CONFIRM
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_buttons(
        db, wa_id,
        body_text=body,
        buttons=[
            {"id": f"{_ID_PREFIX}confirm", "title": _t(lang, "confirm_btn")[:20]},
            {"id": f"{_ID_PREFIX}cancel", "title": _t(lang, "cancel_btn")[:20]},
        ],
    )


async def _do_book(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """Confirm tap → book. OPD issues a queue token; tele books a fixed slot."""
    if session.get("appt_type") == "opd":
        await _book_opd_token(db, redis, wa_id, session)
    else:
        await _book_tele_slot(db, redis, wa_id, session)


async def _book_tele_slot(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    name = await _resolve_patient_name(db, wa_id, session.get("contact_name"))
    req = AriaBookingRequest(
        doctor_id=UUID(session["doctor_id"]),
        slot_id=UUID(session["slot_id"]),
        chief_complaint=_DEFAULT_COMPLAINT,
        patient_name=name,
        patient_phone=wa_id,
        appt_type="teleconsult",
        language=lang,
        consent_given=True,  # the Confirm tap IS the consent + HITL gate
    )
    result = await aria_service.book_via_aria(db, req)
    await _clear_session(redis, wa_id)
    # book_via_aria already returns a localized, patient-facing message.
    await whatsapp_service.send_text(db, wa_id, result.message)
    log.info(
        "whatsapp_booking_result",
        wa_id_suffix=_redact(wa_id),
        success=result.success,
        booking_reference=result.booking_reference,
    )


async def _book_opd_token(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """Issue an OPD queue token via ``opd_booking_service.book_opd_token``.

    First-come/first-served — the patient gets a token number + ETA, not a fixed
    time. The Confirm tap is the consent + HITL gate.
    """
    lang = session["lang"]
    name = await _resolve_patient_name(db, wa_id, session.get("contact_name"))
    try:
        res = await opd_booking_service.book_opd_token(
            db,
            UUID(session["opd_session_id"]),
            patient_name=name,
            patient_phone=wa_id,
            chief_complaint=_DEFAULT_COMPLAINT,
        )
    except (PermissionError, ValueError, LookupError) as exc:
        # session filled between pick + confirm, closed, or vanished.
        await db.rollback()
        await _clear_session(redis, wa_id)
        msg = (
            "माफ़ करें, यह OPD सत्र अभी बुक नहीं हो सका। कृपया दूसरा सत्र चुनें या 92 2805 2805 पर कॉल करें।"
            if lang == "hi"
            else "Sorry, I couldn't book that OPD session (it may have just filled up). "
            "Please pick another session or call 92 2805 2805."
        )
        await whatsapp_service.send_text(db, wa_id, msg)
        log.warning("whatsapp_opd_book_failed", wa_id_suffix=_redact(wa_id), error=str(exc))
        return

    await _clear_session(redis, wa_id)
    token = res["token_number"]
    qpos = res.get("queue_position", token)
    eta = res.get("estimated_visit_time", "")
    eta_hm = eta[11:16] if len(eta) >= 16 else eta  # ISO datetime → HH:MM
    if lang == "hi":
        msg = (
            f"✅ OPD टोकन बुक! टोकन #{token} — {res['doctor_name']}, {res['session_date']} {res['start_time']} बजे।\n"
            f"कतार में आपका स्थान: {qpos} · अनुमानित समय ~{eta_hm}।\n"
            f"कृपया 15 मिनट पहले पहुँचें। किसी बदलाव के लिए 92 2805 2805 पर कॉल करें।"
        )
    else:
        msg = (
            f"✅ OPD token booked! Token #{token} — {res['doctor_name']}, {res['session_date']} at {res['start_time']}.\n"
            f"Your queue position: {qpos} · estimated visit ~{eta_hm}.\n"
            f"Please arrive 15 minutes early. For any changes call 92 2805 2805."
        )
    await whatsapp_service.send_text(db, wa_id, msg)
    log.info("whatsapp_booking_result", wa_id_suffix=_redact(wa_id), success=True, appt_type="opd", token_number=token)


# ── Public entrypoints ──────────────────────────────────────────────────────


async def start_booking(
    db: AsyncSession, redis: Any, message: WhatsAppInboundMessage, contact_name: Optional[str] = None
) -> None:
    """Kick off a fresh booking session at the specialty step."""
    wa_id = message.from_
    lang = await whatsapp_lang_service.resolve(redis, wa_id, message.extract_text() or "")
    session = {"step": STEP_SPECIALTY, "lang": lang, "contact_name": contact_name, "strays": 0}
    await _send_specialty_picker(db, redis, wa_id, session)


async def handle_inbound_booking(
    db: AsyncSession, redis: Any, message: WhatsAppInboundMessage, contact_name: Optional[str] = None
) -> bool:
    """Route one inbound to the booking flow, if it belongs to it.

    Returns ``True`` when the booking flow consumed the message (so the router
    must not also hand it to Aria): a ``bk:`` tap was processed, an active
    session was advanced/nudged, or a cold "book appointment" started the flow.
    Returns ``False`` when there is no booking context — Aria still gets a turn.

    Never raises: the router's per-message try/except is the backstop, matching
    the fire-and-forget shape of the identity / no-show handlers.
    """
    wa_id = message.from_
    reply_id = _reply_id(message)
    session = await _load_session(redis, wa_id)

    # 1. A namespaced tap — always ours, even with no live session (a doctor
    #    tapped from an Aria search list starts a fresh booking here).
    if reply_id.startswith(_ID_PREFIX):
        await _dispatch_tap(db, redis, message, reply_id, session, contact_name)
        return True

    # 2. Free text / other reply while a booking is live.
    if session is not None:
        text = (message.extract_text() or "").lower().strip()
        if text in ("cancel", "stop", "रद्द", "cancel booking"):
            await _clear_session(redis, wa_id)
            await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "cancelled"))
            return True
        session["strays"] = int(session.get("strays", 0)) + 1
        if session["strays"] >= _MAX_STRAYS:
            # Patient clearly wants to talk, not tap — hand back to Aria.
            await _clear_session(redis, wa_id)
            return False
        await _save_session(redis, wa_id, session)
        await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "stray"))
        return True

    # 3. Cold start on an explicit booking request.
    if _is_booking_trigger(message):
        await start_booking(db, redis, message, contact_name)
        return True

    return False


async def _dispatch_tap(
    db: AsyncSession,
    redis: Any,
    message: WhatsAppInboundMessage,
    reply_id: str,
    session: Optional[dict],
    contact_name: Optional[str],
) -> None:
    """Advance the state machine one step for a ``bk:`` interactive tap."""
    wa_id = message.from_
    # Strip the ``bk:`` prefix → "<kind>:<value>" (value may itself be empty).
    kind, _, value = reply_id[len(_ID_PREFIX):].partition(":")

    # Any tap (re)starts a fresh session baseline when none is live — e.g. a
    # doctor tapped straight from an Aria search list. Language comes from the
    # persisted per-conversation preference (set on the user's first message).
    if session is None:
        lang = await whatsapp_lang_service.resolve(redis, wa_id, message.extract_text() or "")
        session = {"lang": lang, "contact_name": contact_name, "strays": 0}
    session["strays"] = 0  # a valid tap resets the stray counter
    if contact_name and not session.get("contact_name"):
        session["contact_name"] = contact_name

    if kind == "cancel":
        await _clear_session(redis, wa_id)
        await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "cancelled"))
        return

    if kind == "spec":
        session["specialty_slug"] = value
        await _send_city_picker(db, redis, wa_id, session)
        return

    if kind == "city":
        session["city"] = value
        await _send_doctor_picker(db, redis, wa_id, session)
        return

    if kind == "doc":
        info = await _load_doctor(db, UUID(value))
        if info is None:
            await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "no_doctors"))
            await _clear_session(redis, wa_id)
            return
        session.update(info)  # doctor_id, doctor_name, specialty, city, hospital, fee
        await _send_type_picker(db, redis, wa_id, session)
        return

    if kind == "type":
        session["appt_type"] = value if value in ("opd", "teleconsult") else "opd"
        if session["appt_type"] == "opd":
            await _send_opd_session_picker(db, redis, wa_id, session)  # token queue
        else:
            await _send_date_picker(db, redis, wa_id, session)         # tele slots
        return

    if kind == "opdsess":
        session["opd_session_id"] = value
        inter = message.interactive
        reply = (inter.list_reply or inter.button_reply) if inter is not None else None
        session["opd_session_label"] = reply.title if reply else "OPD session"
        await _send_confirm(db, redis, wa_id, session)
        return

    if kind == "date":
        session["date"] = value
        await _send_slot_picker(db, redis, wa_id, session)
        return

    if kind == "slot":
        slot_title = ""
        inter = message.interactive
        if inter is not None:
            reply = inter.list_reply or inter.button_reply
            slot_title = reply.title if reply else ""
        session["slot_id"] = value
        session["slot_label"] = slot_title or "selected time"
        await _send_confirm(db, redis, wa_id, session)
        return

    if kind == "confirm":
        has_target = session.get("slot_id") or session.get("opd_session_id")
        if not session.get("doctor_id") or not has_target:
            await _clear_session(redis, wa_id)
            await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "expired"))
            return
        await _do_book(db, redis, wa_id, session)
        return

    # Unknown ``bk:`` kind — treat as a stray nudge rather than crash.
    await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "stray"))
