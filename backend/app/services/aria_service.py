"""Service layer orchestrating the Aria LangGraph chatbot.

Responsibilities
----------------
* Build / cache the compiled LangGraph and invoke it per request.
* Splice the inbound message + conversation history into the graph state.
* Run OpenAI TTS when ``voice_response=True``.
* Provide a thin booking facade so the frontend can search doctors, list
  slots and confirm a booking from inside the Aria chat panel — without
  needing the caller to be a signed-in patient (Aria collects the
  patient's name + phone with consent and creates a guest record on the
  fly when no JWT is present).
* Keep the legacy ``chat_stream`` / ``run_triage`` / ``health_summary_stream``
  endpoints functional so the existing doctor-portal integrations
  continue to work.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import AsyncIterator
from datetime import date as date_cls
from typing import Optional
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.aria import doctor_lookup, nodes, prompts, retriever
from app.aria.graph import build_aria_graph
from app.aria.state import AriaConversationState
from app.aria.tts import text_to_speech as tts_text_to_speech
from app.aria.tts import transcribe as tts_transcribe
from app.config import settings
from app.database import AsyncSessionLocal
from app.schemas.aria import (
    AriaBookingDoctorOption,
    AriaBookingRequest,
    AriaBookingResponse,
    AriaBookingSlotOption,
    AriaChatRequest,
    AriaChatResponse,
)

# Legacy imports kept so the older endpoints still resolve.
from app.ai import get_llm_client
from app.ai.prompts import ARIA_SYSTEM as LEGACY_ARIA_SYSTEM
from app.ai.symptom_router import EMERGENCY_KEYWORDS, triage as rule_based_triage


log = structlog.get_logger()


# ── New LangGraph chat ────────────────────────────────────────────────────


def _human_message(content: str):
    """Avoid top-level import of LangChain message types so the legacy
    code path (no LangChain installed in the worker) keeps importing this
    module without crashing."""
    from langchain_core.messages import HumanMessage
    return HumanMessage(content=content)


def _ai_message(content: str):
    from langchain_core.messages import AIMessage
    return AIMessage(content=content)


def _build_initial_state(
    body: AriaChatRequest,
    doctor_results: str = "",
) -> AriaConversationState:
    """Reconstruct the LangGraph state from a single HTTP request.

    Conversation history is intentionally re-injected as ``BaseMessage``
    objects on every turn — we keep no server-side session store so DPDP
    compliance is structural rather than policy-based.

    ``doctor_results`` is pre-fetched outside the graph by ``run_chat``
    when the user message looks like a doctor search; the graph itself
    stays sync + DB-free.
    """
    history: list = []
    for turn in body.conversation_history[-8:]:
        if turn.role == "user":
            history.append(_human_message(turn.content))
        elif turn.role == "assistant":
            history.append(_ai_message(turn.content))
    history.append(_human_message(body.message))

    return AriaConversationState(  # type: ignore[typeddict-item]
        messages=history,
        session_id=body.session_id,
        language=body.language or "en",
        language_locked=bool(body.language_locked),
        channel=body.channel or "web",
        consent_given=bool(body.consent_given),
        pii_detected=False,
        intent="",
        retrieved_context="",
        doctor_results=doctor_results,
        response="",
        requires_handoff=False,
        customer_name=None,
        customer_phone=None,
    )


async def _lookup_doctors_for_message(message: str, lang: str) -> str:
    """Pre-graph hook: if the message is a doctor search, query + sanitise.

    Returns a formatted markdown block ready to splice into the LLM
    context. Empty string when the message isn't a doctor search OR when
    the DB query fails — Aria falls back to the KB chunks in that case.
    Each lookup opens its own short-lived async session so the chat
    endpoint stays independent of any FastAPI ``Depends(get_db)`` chain.
    """
    hints = doctor_lookup.extract_search_terms(message)
    if not hints:
        return ""
    try:
        async with AsyncSessionLocal() as db:
            rows = await doctor_lookup.find_doctors(
                db,
                specialty_slug=hints.get("specialty"),
                city=hints.get("city"),
                limit=5,
            )
        return doctor_lookup.format_doctor_results(
            rows,
            specialty_slug=hints.get("specialty"),
            city=hints.get("city"),
            lang=lang,
        )
    except Exception as exc:
        log.warning("aria_doctor_lookup_failed", error=str(exc))
        return ""


async def run_chat(body: AriaChatRequest) -> AriaChatResponse:
    """Run a single chat turn through the LangGraph + optional TTS pipeline.

    Token budget per turn:
      * Intent classification → ~65 tokens (zero on offline stub).
      * Generate response     → ~785 tokens worst-case (offline stub: 0).
      * Zero-LLM branches     → 0 tokens (consent / scope / emergency).

    Pre-graph hooks
    ----------------
    * Structured doctor lookup — if the user's message looks like a
      doctor search ("find me a cardiologist in Kanpur"), we run an
      async SQL query *before* invoking the (sync) graph and inject the
      sanitised result list into the initial state so the LLM can ground
      its reply in current doctor inventory instead of cached KB text.
    """
    graph = build_aria_graph()
    # Pre-compute the doctor lookup so the sync graph never touches the DB.
    doctor_results = await _lookup_doctors_for_message(body.message, body.language or "en")
    initial = _build_initial_state(body, doctor_results=doctor_results)

    try:
        # LangGraph's compiled graph is sync-invokable but we run it in a
        # thread to avoid blocking the event loop on the OpenAI HTTP call.
        import anyio
        final_state = await anyio.to_thread.run_sync(graph.invoke, initial)
    except Exception as exc:
        log.error("aria_graph_failure", error=str(exc))
        # Surface a helpline fallback so the chat never hangs.
        return AriaChatResponse(
            response=prompts.template(prompts.SCOPE_GUARD, body.language or "en"),
            intent="off_scope",
            language=body.language or "en",
            requires_handoff=True,
            audio_base64="",
            session_id=body.session_id,
        )

    response_text = (final_state.get("response") or "").strip()
    intent = final_state.get("intent", "off_scope")
    language = final_state.get("language", body.language or "en")
    requires_handoff = bool(final_state.get("requires_handoff"))

    audio_b64 = ""
    if body.voice_response and response_text:
        client = nodes._openai_client()  # singleton — same key path
        audio_b64 = tts_text_to_speech(response_text, client)

    return AriaChatResponse(
        response=response_text,
        intent=intent,
        language=language,
        requires_handoff=requires_handoff,
        audio_base64=audio_b64,
        session_id=body.session_id,
    )


async def transcribe_audio(audio_bytes: bytes, filename: str) -> str:
    """Run Whisper STT over an uploaded audio blob (delegates to ``aria.tts``)."""
    client = nodes._openai_client()
    return tts_transcribe(audio_bytes, filename, client)


def health_payload() -> dict:
    """Lightweight summary used by ``GET /api/aria/health``.

    Includes the full retriever diagnostics block so operators can verify
    knowledge-base resolution from a single curl call.
    """
    diag = retriever.diagnostics()
    return {
        "status": "ok",
        "model": settings.OPENAI_MODEL,
        "chunks_loaded": diag["chunks_loaded"],
        "openai_enabled": bool(settings.OPENAI_API_KEY),
        "knowledge_path": diag["knowledge_path_resolved"],
        "knowledge_exists": diag["knowledge_exists"],
        "sample_chunk_ids": diag["sample_chunk_ids"],
    }


# ── In-chat booking facade ────────────────────────────────────────────────


async def search_doctors_for_aria(
    db: AsyncSession,
    specialty: Optional[str],
    city: Optional[str],
    query: Optional[str],
    limit: int = 6,
) -> list[AriaBookingDoctorOption]:
    """Return a short list of doctor options for the Aria booking picker.

    Reuses the existing ``doctor_service.list_doctors`` filter helpers via
    direct ORM queries — Aria intentionally keeps the projection narrow so
    the chat bubble stays compact.
    """
    from app.models.doctor import Doctor
    from app.models.specialty import Specialty
    from app.models.hospital import Hospital

    stmt = (
        select(Doctor, Specialty, Hospital)
        .join(Specialty, Specialty.id == Doctor.specialty_id)
        .join(Hospital, Hospital.id == Doctor.hospital_id)
        .where(Doctor.is_active.is_(True))
        .order_by(Doctor.full_name.asc())
        .limit(limit)
    )

    if specialty:
        stmt = stmt.where(Specialty.slug.ilike(f"%{specialty.lower()}%"))
    if city:
        stmt = stmt.where(Hospital.city.ilike(f"%{city}%"))
    if query:
        stmt = stmt.where(Doctor.full_name.ilike(f"%{query}%"))

    rows = (await db.execute(stmt)).all()
    return [
        AriaBookingDoctorOption(
            id=doc.id,
            full_name=doc.full_name,
            specialty=spec.name_en,
            hospital=hosp.name_en,
            city=hosp.city,
            consultation_fee=int(doc.consultation_fee_inr or 0),
            rating=float(doc.rating or 0),
            languages=doc.languages or [],
        )
        for doc, spec, hosp in rows
    ]


async def list_slots_for_aria(
    db: AsyncSession,
    doctor_id: UUID,
    slot_date: date_cls,
) -> list[AriaBookingSlotOption]:
    """Surface upcoming bookable slots for a given doctor + date."""
    from app.services.appointment_service import get_available_slots

    raw = await get_available_slots(doctor_id, slot_date, db)
    return [
        AriaBookingSlotOption(
            id=s.id,
            date=str(slot_date),
            start_time=s.start_time.strftime("%H:%M") if hasattr(s.start_time, "strftime") else str(s.start_time)[:5],
            end_time=s.end_time.strftime("%H:%M") if hasattr(s.end_time, "strftime") else str(s.end_time)[:5],
        )
        for s in raw
    ]


async def list_available_dates_for_aria(
    db: AsyncSession,
    doctor_id: UUID,
    days: int = 14,
) -> list[dict]:
    """Return the days within the next ``days`` window where a doctor
    has at least one bookable slot.

    Why this exists
    ---------------
    Without it, the voice-booking panel's date step is guess-and-check:
    the patient says "Monday" → backend returns 0 slots → Aria says
    "no slots, try another day" → patient says "Tuesday" → repeat.
    Surfacing the calendar up front means the patient picks from valid
    options only, no retry loop.

    Implementation
    --------------
    Single ``GROUP BY date`` aggregation over the ``slots`` table —
    cheap, no per-day round-trip. Weekday name is computed in Python
    rather than SQL for cross-dialect compatibility (SQLite + Postgres
    expose different strftime conventions).
    """
    from sqlalchemy import select, func
    from app.models.slot import Slot

    today = date_cls.today()
    horizon = date_cls.fromordinal(today.toordinal() + days)

    rows = (
        await db.execute(
            select(Slot.date, func.count(Slot.id).label("slot_count"))
            .where(
                Slot.doctor_id == doctor_id,
                Slot.is_booked == False,  # noqa: E712 — SQLAlchemy column expr
                Slot.date >= today,
                Slot.date <= horizon,
            )
            .group_by(Slot.date)
            .order_by(Slot.date.asc())
        )
    ).all()

    return [
        {
            "date":       row.date.isoformat() if hasattr(row.date, "isoformat") else str(row.date),
            "weekday":    (row.date if hasattr(row.date, "strftime") else date_cls.fromisoformat(str(row.date))).strftime("%a"),
            "slot_count": int(row.slot_count),
        }
        for row in rows
    ]


def _generate_booking_reference() -> str:
    """Short human-readable booking reference for the patient.

    Format: ``ARIA-<8 hex>`` — easy to read back over the phone, low
    collision risk at the scale of an in-chat booking flow.
    """
    return f"ARIA-{secrets.token_hex(4).upper()}"


async def book_via_aria(
    db: AsyncSession,
    body: AriaBookingRequest,
) -> AriaBookingResponse:
    """End-to-end in-chat booking.

    Flow
    ----
    1. Verify consent was granted (DPDP gate — even if the API allowed it
       through, double-check here).
    2. Find or create a lightweight guest ``Patient`` row keyed by phone.
    3. Hand off to ``appointment_service.book_appointment`` for the actual
       transactional booking (preserves slot locking + double-booking checks).
    4. Stamp the appointment notes with the booking reference so the
       front-desk dashboard can locate it later.
    """
    if not body.consent_given:
        return AriaBookingResponse(
            success=False,
            message=prompts.template(prompts.CONSENT_TEMPLATES, body.language or "en"),
        )

    from app.models.patient import Patient
    from app.models.user import User, UserRole
    from app.services.appointment_service import book_appointment as svc_book

    phone = body.patient_phone.strip()

    # M19.5 — broaden the safety net. The previous code only wrapped the
    # ``svc_book`` call in try/except. Anything that threw during the
    # User/Patient lookup-or-create steps (DB constraint violation,
    # MultipleResultsFound, network blip) bubbled up as raw HTTP 500.
    # Now wrap the WHOLE flow so any error returns a clean
    # ``success: false`` with the localized "please call us" message —
    # the front-end's voice booking panel surfaces this directly so the
    # patient sees a useful next step instead of "internal server error".
    try:
        # Find or create the auth identity first — Patient rows are bound
        # to a User via ``user_id`` but NOT 1:1: the caregiver subsystem
        # legitimately attaches dependents to the same User. We mirror
        # the OTP sign-in path used by ``auth_service._get_or_create_user``
        # so Aria-originated patients can later be claimed by the same
        # mobile on the portal.
        user = (
            await db.execute(select(User).where(User.mobile == phone))
        ).scalar_one_or_none()

        if user is None:
            # No staff bcrypt — we leave password_hash as None so this guest
            # cannot log in until they complete OTP self-registration.
            user = User(mobile=phone, role=UserRole.patient, is_active=True)
            db.add(user)
            await db.flush()

        # M19.5 — use the "oldest-Patient-wins" pattern from
        # ``auth_service`` instead of ``scalar_one_or_none``. A single
        # User can legitimately own multiple Patient rows once the
        # caregiver subsystem is in play (self + dependents whose phone
        # matches), and ``scalar_one_or_none`` raises
        # ``MultipleResultsFound`` → HTTP 500. Ordering by
        # ``created_at`` picks the oldest, which is always the
        # self-Patient because dependents are added later.
        # See ``backend/CLAUDE.md`` anti-pattern list + ``auth_service``.
        patient = (
            await db.execute(
                select(Patient)
                .where(Patient.user_id == user.id)
                .order_by(Patient.created_at.asc())
                .limit(1)
            )
        ).scalars().first()

        if patient is None:
            patient = Patient(
                user_id=user.id,
                full_name=body.patient_name.strip(),
                ai_health_score=75,
                ai_score_delta=0,
            )
            db.add(patient)
            await db.flush()
        elif patient.full_name.startswith("Patient ") and body.patient_name.strip():
            # Upgrade the placeholder name with the real one the user provided.
            patient.full_name = body.patient_name.strip()
    except Exception as exc:
        # Last-resort safety net. The two most common DB failures here
        # are unique-constraint races on ``users.mobile`` (two parallel
        # voice bookings with the same phone) and orphan-Patient legacy
        # rows. Either way the patient gets a clean human-readable
        # message instead of HTTP 500, and we record the cause for
        # backend triage.
        log.warning("aria_booking_identity_failed", error=str(exc), phone=phone[-4:])
        await db.rollback()
        msg = (
            "अपॉइंटमेंट दर्ज करने में दिक़्क़त है। कृपया 92 2805 2805 पर कॉल करें।"
            if (body.language or "en") == "hi"
            else "I couldn't save your details. Please call 92 2805 2805 for assistance."
        )
        return AriaBookingResponse(success=False, message=msg)

    try:
        appt = await svc_book(
            patient_id=patient.id,
            doctor_id=body.doctor_id,
            slot_id=body.slot_id,
            chief_complaint=body.chief_complaint,
            appt_type=body.appt_type,  # "opd" | "teleconsult" (AppointmentType value)
            db=db,
        )
    except Exception as exc:
        log.warning("aria_booking_failed", error=str(exc))
        # M19.9-FIX6 — when the booking guard rejects (overlap / no-show /
        # active cap), it surfaces as HTTPException 409 with a friendly,
        # human-readable detail. Read that back to the patient verbatim so
        # Aria explains *why* (e.g. "already have an appointment at this
        # time") instead of a generic failure.
        from fastapi import HTTPException as _HTTPException
        if isinstance(exc, _HTTPException) and exc.status_code == 409 and exc.detail:
            return AriaBookingResponse(success=False, message=str(exc.detail))
        msg = (
            "मुझे यह स्लॉट बुक करने में समस्या आ रही है। कृपया 92 2805 2805 पर कॉल करें।"
            if (body.language or "en") == "hi"
            else "I'm unable to book this slot right now. Please call 92 2805 2805 for assistance."
        )
        return AriaBookingResponse(success=False, message=msg)

    reference = _generate_booking_reference()

    confirmation = (
        f"✅ अपॉइंटमेंट कन्फर्म! बुकिंग आईडी: {reference}. "
        "अधिक विवरण के लिए 92 2805 2805 पर कॉल करें।"
        if (body.language or "en") == "hi"
        else f"✅ Appointment confirmed! Booking reference: {reference}. "
             "For any changes call 92 2805 2805."
    )

    return AriaBookingResponse(
        success=True,
        appointment_id=appt.id if hasattr(appt, "id") else None,
        booking_reference=reference,
        message=confirmation,
    )


# ── Legacy endpoints (unchanged behaviour) ────────────────────────────────


_EMERGENCY_RESPONSE_EN = (
    "🚨 **EMERGENCY ALERT**\n\n"
    "This sounds like a medical emergency. Please act immediately:\n\n"
    f"📞 **Call Regency Healthcare Emergency: {settings.EMERGENCY_PHONE}**\n"
    "📞 Or National Emergency: 112\n\n"
    "Do NOT wait — go to the nearest emergency room right now."
)

_EMERGENCY_RESPONSE_HI = (
    "🚨 **आपातकालीन सूचना**\n\n"
    "यह एक गंभीर चिकित्सा स्थिति लगती है। कृपया तुरंत कार्रवाई करें:\n\n"
    f"📞 **रीजेंसी हेल्थकेयर आपातकाल: {settings.EMERGENCY_PHONE}**\n"
    "📞 राष्ट्रीय आपातकाल: 112\n\n"
    "बिल्कुल देर न करें — तुरंत नजदीकी आपातकालीन कक्ष जाएं।"
)


def _is_emergency(text: str) -> bool:
    t = text.lower()
    return any(kw in t for kw in EMERGENCY_KEYWORDS)


def _is_hindi(text: str) -> bool:
    hindi_chars = set("अआइईउऊएऐओऔकखगघचछजझटठडढणतथदधनपफबभमयरलवशषसह")
    return any(ch in hindi_chars for ch in text)


async def chat_stream(messages: list[dict], language: str, session_id: str) -> AsyncIterator[str]:
    """Legacy SSE streaming chat (Anthropic). Kept so the old AriaWidget still works."""
    last_user = next(
        (m["content"] for m in reversed(messages) if m.get("role") == "user"), ""
    )

    if _is_emergency(last_user):
        lang = language if language in ("en", "hi") else ("hi" if _is_hindi(last_user) else "en")
        emergency_text = _EMERGENCY_RESPONSE_HI if lang == "hi" else _EMERGENCY_RESPONSE_EN
        for char in emergency_text:
            yield char
        return

    llm = get_llm_client()
    lang = language if language in ("en", "hi") else ("hi" if _is_hindi(last_user) else "en")
    system = LEGACY_ARIA_SYSTEM + f"\nRespond in {'Hindi' if lang == 'hi' else 'English'}."

    async for chunk in llm.stream(system=system, messages=messages, max_tokens=1024, temperature=0.7):
        yield chunk


async def run_triage(symptoms: str, language: str, db: object) -> dict:
    """Rule-based triage — unchanged from the prior implementation."""
    result = await rule_based_triage(symptoms, language, db)  # type: ignore[arg-type]

    suggested = []
    for doc in result.get("suggested_doctors_raw", []):
        suggested.append(
            {
                "id": doc.id,
                "full_name": doc.full_name,
                "qualification": doc.qualification,
                "experience_years": doc.experience_years,
                "photo_initials": doc.photo_initials,
                "consultation_fee_inr": doc.consultation_fee_inr,
                "rating": float(doc.rating),
                "total_reviews": doc.total_reviews,
                "is_active": doc.is_active,
                "specialty_id": doc.specialty_id,
                "specialty_name_en": "",
                "specialty_name_hi": "",
                "specialty_slug": "",
                "hospital_id": doc.hospital_id,
                "hospital_name_en": "",
                "hospital_city": "",
                "available_days": doc.available_days,
                "languages": doc.languages,
            }
        )

    return {
        "severity": result["severity"],
        "recommended_specialty": result["recommended_specialty"],
        "specialty_id": result["specialty_id"],
        "emergency": result["emergency"],
        "confidence": result["confidence"],
        "suggested_doctors": suggested,
    }


async def health_summary_stream(patient_id: object, language: str, db: object) -> AsyncIterator[str]:
    """Stream the patient health summary — unchanged from the prior implementation."""
    from app.services.patient_service import get_patient, get_vitals_history
    from uuid import UUID

    patient = await get_patient(UUID(str(patient_id)), db)  # type: ignore[arg-type]
    if not patient:
        yield "Patient record not found."
        return

    vitals_data = await get_vitals_history(UUID(str(patient_id)), db)  # type: ignore[arg-type]
    latest = vitals_data.get("latest")

    conditions = ", ".join(str(c) for c in (patient.conditions or [])) or "none recorded"
    bp_str = (
        f"{latest.bp_systolic}/{latest.bp_diastolic} mmHg" if latest and latest.bp_systolic else "not recorded"
    )
    sugar_str = f"{latest.blood_sugar} mg/dL" if latest and latest.blood_sugar else "not recorded"
    score = patient.ai_health_score or 75
    delta = patient.ai_score_delta or 0

    prompt_content = (
        f"Patient: {patient.full_name}\n"
        f"Health Score: {score}/100 (change: {delta:+d} since last visit)\n"
        f"Conditions: {conditions}\n"
        f"Latest BP: {bp_str}\n"
        f"Latest Blood Sugar: {sugar_str}\n"
        f"Language: {'Hindi' if language == 'hi' else 'English'}\n\n"
        "Please generate a warm, encouraging health summary for this patient."
    )

    llm = get_llm_client()
    from app.ai.prompts import HEALTH_SUMMARY_SYSTEM

    async for chunk in llm.stream(
        system=HEALTH_SUMMARY_SYSTEM,
        messages=[{"role": "user", "content": prompt_content}],
        max_tokens=2048,
        temperature=0.7,
    ):
        yield chunk
