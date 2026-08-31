"""Service layer orchestrating the Aria LangGraph chatbot.

Responsibilities
----------------
* Build / cache the compiled LangGraph and invoke it per request.
* Splice the inbound message + conversation history into the graph state.
* Provide a thin booking facade so the frontend can search doctors, list
  slots/sessions and confirm a booking from inside the Aria chat panel —
  without needing the caller to be a signed-in patient (Aria collects the
  patient's name + phone with consent and creates a guest record on the
  fly when no JWT is present). ``book_via_aria`` branches on
  ``appt_type``: OPD issues a token via ``opd_booking_service`` (the same
  token/session queue WhatsApp and front-desk use); Teleconsult books a
  clock-time ``Slot`` via ``appointment_service`` — these are genuinely
  different mechanisms, not two labels over one code path.
* Keep the legacy ``chat_stream`` / ``run_triage`` / ``health_summary_stream``
  endpoints functional so the existing doctor-portal integrations
  continue to work.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import AsyncIterator
from datetime import date as date_cls
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

import structlog
from sqlalchemy import case, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.aria import doctor_lookup, prompts, retriever
from app.aria.graph import build_aria_graph
from app.aria.state import AriaConversationState
from app.config import settings
from app.database import AsyncSessionLocal
from app.schemas.aria import (
    AriaBookingDoctorOption,
    AriaBookingRequest,
    AriaBookingResponse,
    AriaBookingSlotOption,
    AriaChatRequest,
    AriaChatResponse,
    AriaRescheduleRequest,
)
from app.services.demo_profile_guard import assert_mobile_not_protected
from app.utils.validators import normalize_mobile_for_matching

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
        # Set by identity-aware channels (WhatsApp resolves it from the
        # number's link) so the generate node can address the patient by name.
        customer_name=(body.customer_name or "").strip() or None,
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

    return AriaChatResponse(
        response=response_text,
        intent=intent,
        language=language,
        requires_handoff=requires_handoff,
        audio_base64="",
        session_id=body.session_id,
    )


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


def _normalise_specialty(specialty: str) -> str:
    """Canonical slug form of a caller-supplied specialty.

    Accepts the slug itself ("general-medicine"), the display name
    ("General Medicine") and the common Greek-prefix shorthands the keyword
    tables emit ("cardio", "neuro").
    """
    return specialty.strip().lower().replace(" ", "-")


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
        .limit(limit)
    )

    if specialty:
        term = _normalise_specialty(specialty)
        # PREFIX, never substring. This was ``slug ILIKE '%term%'``, and
        # "neurology" CONTAINS "urology" — so a caller asking for a urologist
        # was offered Dr. Abhijeet Gupta (Neurology) first, purely because he
        # sorts earlier alphabetically. It happened on a live voice call: the
        # caller asked three times what the doctor actually treats and gave up
        # on the booking. Anchoring at the start keeps the Greek-prefix
        # shorthands working ("cardio" → cardiology, "neuro" → neurology)
        # while making that class of collision impossible.
        stmt = stmt.where(
            or_(
                Specialty.slug == term,
                Specialty.slug.ilike(f"{term}%"),
                Specialty.name_en.ilike(term),
            )
        )
        # An exact slug hit outranks a prefix one, so asking for "neuro"
        # cannot bury Neurology under Neurosurgery.
        stmt = stmt.order_by(
            case((Specialty.slug == term, 0), else_=1), Doctor.full_name.asc()
        )
    else:
        stmt = stmt.order_by(Doctor.full_name.asc())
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
            experience_years=int(doc.experience_years or 0),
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

    Powers the WhatsApp booking date picker so the patient chooses from
    valid days only, no guess-and-check loop. Single ``GROUP BY date``
    aggregation over the ``slots`` table — cheap, no per-day round-trip.
    Weekday name is computed in Python for cross-dialect compatibility.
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
    redis=None,
) -> AriaBookingResponse:
    """End-to-end in-chat booking.

    Flow
    ----
    1. Verify consent was granted (DPDP gate — even if the API allowed it
       through, double-check here).
    2. Resolve the patient. Two paths, kept deliberately separate rather
       than unified, to avoid changing the identity semantics of the
       already-shipped chat flow:
       - Public-web chat (``patient_id`` unset): resolve/create a guest
         ``Patient`` by phone, "oldest-Patient-wins" — no OTP. This is the
         exact code that's been live since Phase 1; touching its semantics
         would silently regress it.
       - Aria-Voice phone sidecar / WhatsApp (``patient_id`` set): the
         caller-id / WhatsApp identity gate has already picked a Patient
         from the phone's roster; ownership is re-validated server-side
         via ``booking_identity.resolve_online_patient``.
    3. Branch on ``appt_type``: OPD hands off to
       ``opd_booking_service.book_opd_token`` (token/session queue,
       capacity-checked); Teleconsult hands off to
       ``appointment_service.book_appointment`` (slot locking +
       double-booking checks) — see the schema docstring on
       ``AriaBookingRequest`` for why these can't share a code path.
    4. On success, persist a timestamped, policy-versioned ``Consent``
       row (``purpose="aria_booking"``) — the audit trail for this
       booking's DPDP consent, independent of the transient
       ``consent_given`` flag the request carried.
    5. Stamp the response with the booking reference (+ token/ETA for
       OPD) so the front-desk dashboard / patient can locate it later.
    """
    if not body.consent_given:
        return AriaBookingResponse(
            success=False,
            message=prompts.template(prompts.CONSENT_TEMPLATES, body.language or "en"),
        )

    from app.services.appointment_service import book_appointment as svc_book

    # Normalize before matching — Aria's chat/voice channels receive phones
    # in inconsistent raw formats that otherwise fail to match the
    # bare-10-digit format stored on ``User.mobile`` at portal registration,
    # creating an orphan Patient instead of linking the existing account
    # (M19.9 sync bug).
    phone = normalize_mobile_for_matching(body.patient_phone)

    # M19.5 — broaden the safety net. The previous code only wrapped the
    # ``svc_book`` call in try/except. Anything that threw during the
    # User/Patient lookup-or-create steps (DB constraint violation,
    # MultipleResultsFound, network blip) bubbled up as raw HTTP 500.
    # Now wrap the WHOLE flow so any error returns a clean
    # ``success: false`` with the localized "please call us" message —
    # the front-end's voice booking panel surfaces this directly so the
    # patient sees a useful next step instead of "internal server error".
    try:
        if body.patient_id is not None:
            # Family-member booking (Aria-Voice phone bot / WhatsApp identity
            # gate): the caller picks a Patient from the phone's roster and
            # passes its id. Ownership is re-validated against the phone here
            # via ``booking_identity.resolve_online_patient``.
            from app.services import booking_identity

            patient = await booking_identity.resolve_online_patient(
                db, phone=phone, patient_id=body.patient_id,
                new_patient_name=body.patient_name, new_patient_dob=None,
            )
        else:
            from app.models.patient import Patient
            from app.models.user import User, UserRole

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
                assert_mobile_not_protected(phone)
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
                    full_name=(body.patient_name or "").strip(),
                    ai_health_score=75,
                    ai_score_delta=0,
                )
                db.add(patient)
                await db.flush()
            elif patient.full_name.startswith("Patient ") and (body.patient_name or "").strip():
                # Upgrade the placeholder name with the real one the user provided.
                patient.full_name = body.patient_name.strip()
    except ValueError as exc:
        # booking_identity's domain errors (bad patient_id for this phone,
        # missing name for a new patient) — friendly, not a 500.
        return AriaBookingResponse(success=False, message=str(exc))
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
            "अपॉइंटमेंट दर्ज करने में दिक़्क़त है। कृपया 8127 24 8127 पर कॉल करें।"
            if (body.language or "en") == "hi"
            else "I couldn't save your details. Please call 8127 24 8127 for assistance."
        )
        return AriaBookingResponse(success=False, message=msg)

    token_number: Optional[int] = None
    estimated_visit_time: Optional[str] = None
    queue_position: Optional[int] = None

    try:
        if body.appt_type == "opd":
            # Real OPD SOP — a sequential token against an opd_session,
            # NOT a clock-time slot. Mirrors whatsapp_booking_service /
            # front-desk so Aria-booked OPD appointments show up in the
            # same token queue instead of an invisible slot booking.
            from app.services import opd_booking_service

            result = await opd_booking_service.book_opd_token(
                db,
                session_id=body.session_id,
                patient_id=patient.id,
                chief_complaint=body.chief_complaint,
            )
            appt_id = UUID(result["appointment_id"])
            token_number = result["token_number"]
            estimated_visit_time = result["estimated_visit_time"]
            queue_position = result["queue_position"]
        else:
            appt = await svc_book(
                patient_id=patient.id,
                doctor_id=body.doctor_id,
                slot_id=body.slot_id,
                chief_complaint=body.chief_complaint,
                appt_type=body.appt_type,
                db=db,
            )
            # `book_appointment` returns a dict (`_appt_to_dict`), not an ORM
            # object — `hasattr(appt, "id")` used to always be False here,
            # silently leaving `appointment_id` null on every Teleconsult
            # booking response. Surfaced by Phase 2's cancel/reschedule flows,
            # which need a real id to act on.
            appt_id = appt["id"]
    except Exception as exc:
        log.warning("aria_booking_failed", error=str(exc), appt_type=body.appt_type)
        # M19.9-FIX6 — when the booking guard rejects (overlap / no-show /
        # active cap), or the OPD session is full, it surfaces as a domain
        # error with a friendly, human-readable detail. Read that back to
        # the patient verbatim so Aria explains *why* instead of a generic
        # failure.
        from fastapi import HTTPException as _HTTPException
        if isinstance(exc, _HTTPException) and exc.status_code == 409 and exc.detail:
            return AriaBookingResponse(success=False, message=str(exc.detail))
        if isinstance(exc, PermissionError):
            # book_opd_token raises this when the session is full.
            return AriaBookingResponse(success=False, message=str(exc))
        if isinstance(exc, (LookupError, ValueError)):
            return AriaBookingResponse(success=False, message=str(exc))
        msg = (
            "मुझे यह अपॉइंटमेंट बुक करने में समस्या आ रही है। कृपया 8127 24 8127 पर कॉल करें।"
            if (body.language or "en") == "hi"
            else "I'm unable to book this appointment right now. Please call 8127 24 8127 for assistance."
        )
        return AriaBookingResponse(success=False, message=msg)

    # DPDP audit trail — a timestamped, policy-versioned consent record for
    # this booking event, not just the transient `consent_given` bool the
    # request carried. Only written when consent was actually affirmed;
    # ADR-0006 keeps this consent surface separate from formal-booking
    # consent, but the record still needs to exist per root CLAUDE.md rule 4.
    if body.consent_given:
        from app.models.consent import Consent
        from app.schemas.patient import DPDP_POLICY_VERSION

        # Stamp the browser voice flow with its own purpose so the DPDP
        # audit trail distinguishes it from chat/WhatsApp bookings; every
        # other channel keeps the historical ``aria_booking`` purpose.
        consent_purpose = "aria_voice_booking" if body.channel == "voice" else "aria_booking"
        db.add(
            Consent(
                patient_id=patient.id,
                purpose=consent_purpose,
                version=DPDP_POLICY_VERSION,
                granted_at=datetime.now(timezone.utc),
                is_active=True,
            )
        )
        await db.commit()

    reference = _generate_booking_reference()

    # Persist the reference so cancel/reschedule can look the booking back
    # up later (Phase 2 fix — this used to be generated and shown once,
    # never written anywhere, making "cancel my ARIA-XXXX booking" a dead
    # end no matter what the patient read back to us).
    if appt_id is not None:
        from app.models.appointment import Appointment

        await db.execute(
            update(Appointment)
            .where(Appointment.id == appt_id)
            .values(notes=f"Aria booking ref: {reference}")
        )
        await db.commit()

    if body.appt_type == "opd" and token_number is not None:
        confirmation = (
            f"✅ अपॉइंटमेंट कन्फर्म! आपका टोकन नंबर {token_number} है, "
            f"अनुमानित समय लगभग {estimated_visit_time}. बुकिंग आईडी: {reference}. "
            "अधिक विवरण के लिए 8127 24 8127 पर कॉल करें।"
            if (body.language or "en") == "hi"
            else f"✅ Appointment confirmed! Your token number is {token_number}, "
                 f"estimated visit time around {estimated_visit_time}. Booking reference: {reference}. "
                 "For any changes call 8127 24 8127."
        )
    else:
        confirmation = (
            f"✅ अपॉइंटमेंट कन्फर्म! बुकिंग आईडी: {reference}. "
            "अधिक विवरण के लिए 8127 24 8127 पर कॉल करें।"
            if (body.language or "en") == "hi"
            else f"✅ Appointment confirmed! Booking reference: {reference}. "
                 "For any changes call 8127 24 8127."
        )

    return AriaBookingResponse(
        success=True,
        appointment_id=appt_id,
        booking_reference=reference,
        message=confirmation,
        token_number=token_number,
        estimated_visit_time=estimated_visit_time,
        queue_position=queue_position,
    )


# ── Manage booking — reschedule/cancel (Phase 2) ──────────────────────────
#
# Reuses the phone → User → Patient lookup already established by
# ``book_via_aria`` / ``booking_identity`` rather than requiring a JWT —
# Aria's guest patients have none. Only *active* (not cancelled/completed/
# no_show) appointments are surfaced; a patient can't "manage" a visit
# that's already over.

_ACTIVE_STATUSES = ("confirmed", "waiting", "in_consultation")


async def find_appointments_for_management(
    db: AsyncSession,
    *,
    phone: str,
    booking_reference: Optional[str] = None,
) -> list:
    """Active appointments for the patient(s) under ``phone``.

    Voice channel calls this with just ``phone`` (already OTP-verified).
    Chat channel may also pass ``booking_reference`` to narrow straight to
    one booking when the patient has it handy — matched against the
    ``notes`` column where ``book_via_aria`` persists it.
    """
    from app.models.appointment import Appointment, AppointmentStatus
    from app.models.doctor import Doctor
    from app.models.patient import Patient
    from app.services import booking_identity

    # The phone's full bookable roster — own patients AND active caregiver-
    # linked dependents. Dependents have ``user_id IS NULL``, so the previous
    # ``Patient.user_id == user.id`` filter made a dependent's appointment
    # bookable (member pick) but never listable/cancellable from the same
    # number — the exact trap the voice channel fixed in
    # ``voice_service._patients_for_phone``.
    roster = await booking_identity.roster(phone, db)
    patient_ids = [UUID(p["id"]) for p in roster]
    if not patient_ids:
        return []

    stmt = (
        select(Appointment, Doctor, Patient)
        .join(Doctor, Appointment.doctor_id == Doctor.id)
        .join(Patient, Appointment.patient_id == Patient.id)
        .where(
            Appointment.patient_id.in_(patient_ids),
            Appointment.status.in_([AppointmentStatus(s) for s in _ACTIVE_STATUSES]),
        )
        .order_by(Appointment.appointment_date.asc(), Appointment.appointment_time.asc())
    )
    if booking_reference:
        stmt = stmt.where(Appointment.notes.ilike(f"%{booking_reference.strip()}%"))

    rows = (await db.execute(stmt)).all()
    return [
        {
            "id": appt.id,
            "doctor_id": appt.doctor_id,
            "doctor_name": doc.full_name,
            # Whose appointment this is — family numbers hold bookings for
            # several people, and the manage pickers must say which.
            "patient_name": pat.full_name,
            "appt_type": appt.type.value,
            "status": appt.status.value,
            "date": appt.appointment_date.isoformat(),
            "time": appt.appointment_time.strftime("%H:%M"),
            "booking_reference": (appt.notes or "").replace("Aria booking ref: ", "") or None,
        }
        for appt, doc, pat in rows
    ]


async def cancel_via_aria(
    db: AsyncSession,
    appointment_id: UUID,
    reason: Optional[str],
    language: str,
) -> AriaBookingResponse:
    """Cancel an Aria-managed appointment.

    Thin wrapper over ``appointment_service.cancel_appointment`` — that
    function is already channel-agnostic (used by the formal booking flow
    too) and has no ownership check today; this wrapper doesn't add one
    either (a pre-existing gap tracked separately, not introduced here).

    ``cancel_appointment`` frees a Teleconsult ``Slot`` directly; an OPD
    token needs no explicit release — capacity is derived live from active
    (non-cancelled) appointments (``opd_booking_service.count_active_tokens``),
    so flipping this appointment's status to ``cancelled`` is itself what
    reopens the session for another patient.
    """
    from app.services.appointment_service import cancel_appointment

    try:
        await cancel_appointment(appointment_id, reason, db)
    except Exception as exc:
        from fastapi import HTTPException as _HTTPException
        if isinstance(exc, _HTTPException):
            return AriaBookingResponse(success=False, message=str(exc.detail))
        msg = (
            "अपॉइंटमेंट रद्द करने में समस्या आई। कृपया 8127 24 8127 पर कॉल करें।"
            if language == "hi"
            else "I couldn't cancel that appointment. Please call 8127 24 8127 for assistance."
        )
        return AriaBookingResponse(success=False, message=msg)

    msg = (
        "✅ आपकी अपॉइंटमेंट रद्द कर दी गई है।"
        if language == "hi"
        else "✅ Your appointment has been cancelled."
    )
    return AriaBookingResponse(success=True, appointment_id=appointment_id, message=msg)


async def reschedule_via_aria(
    db: AsyncSession,
    body: AriaRescheduleRequest,
) -> AriaBookingResponse:
    """Reschedule = cancel the old appointment + book a fresh one.

    There is no dedicated "reschedule" primitive in ``appointment_service``
    or ``opd_booking_service`` — modeling it as cancel-then-rebook reuses
    the exact same proven booking paths ``book_via_aria`` already uses
    (token issuance / slot locking) instead of adding a new transactional
    primitive. The old appointment's patient/doctor/complaint carry over;
    only the schedule target changes.
    """
    from app.models.appointment import Appointment
    from app.services.appointment_service import cancel_appointment

    old = (
        await db.execute(select(Appointment).where(Appointment.id == body.appointment_id))
    ).scalar_one_or_none()
    if old is None:
        msg = (
            "यह अपॉइंटमेंट नहीं मिली।" if body.language == "hi" else "That appointment wasn't found."
        )
        return AriaBookingResponse(success=False, message=msg)

    doctor_id = old.doctor_id
    patient_id = old.patient_id
    chief_complaint = old.chief_complaint

    try:
        await cancel_appointment(old.id, "Rescheduled via Aria", db)
    except Exception:
        msg = (
            "पुनर्निर्धारण में समस्या आई। कृपया 8127 24 8127 पर कॉल करें।"
            if body.language == "hi"
            else "I couldn't reschedule that appointment. Please call 8127 24 8127 for assistance."
        )
        return AriaBookingResponse(success=False, message=msg)

    token_number: Optional[int] = None
    estimated_visit_time: Optional[str] = None
    queue_position: Optional[int] = None

    try:
        if body.session_id is not None:
            from app.services import opd_booking_service

            result = await opd_booking_service.book_opd_token(
                db, session_id=body.session_id, patient_id=patient_id,
                chief_complaint=chief_complaint,
            )
            new_appt_id = UUID(result["appointment_id"])
            token_number = result["token_number"]
            estimated_visit_time = result["estimated_visit_time"]
            queue_position = result["queue_position"]
        else:
            from app.services.appointment_service import book_appointment as _svc_book

            appt = await _svc_book(
                patient_id=patient_id, doctor_id=doctor_id, slot_id=body.slot_id,
                chief_complaint=chief_complaint, appt_type="teleconsult", db=db,
            )
            new_appt_id = appt["id"]
    except Exception as exc:
        from fastapi import HTTPException as _HTTPException
        if isinstance(exc, (_HTTPException, PermissionError, LookupError, ValueError)):
            detail = exc.detail if isinstance(exc, _HTTPException) else str(exc)
            return AriaBookingResponse(success=False, message=str(detail))
        msg = (
            "पुनर्निर्धारण में समस्या आई। कृपया 8127 24 8127 पर कॉल करें।"
            if body.language == "hi"
            else "I couldn't reschedule that appointment. Please call 8127 24 8127 for assistance."
        )
        return AriaBookingResponse(success=False, message=msg)

    reference = _generate_booking_reference()
    from app.models.appointment import Appointment as _Appt
    await db.execute(
        update(_Appt).where(_Appt.id == new_appt_id).values(notes=f"Aria booking ref: {reference}")
    )
    await db.commit()

    msg = (
        f"✅ आपकी अपॉइंटमेंट फिर से बुक हो गई! बुकिंग आईडी: {reference}."
        if body.language == "hi"
        else f"✅ Your appointment has been rescheduled! Booking reference: {reference}."
    )
    return AriaBookingResponse(
        success=True, appointment_id=new_appt_id, booking_reference=reference, message=msg,
        token_number=token_number, estimated_visit_time=estimated_visit_time,
        queue_position=queue_position,
    )


# ── Legacy endpoints (unchanged behaviour) ────────────────────────────────


_EMERGENCY_RESPONSE_EN = (
    "🚨 **EMERGENCY ALERT**\n\n"
    "This sounds like a medical emergency. Please act immediately:\n\n"
    f"📞 **Call Saral Healthcare Emergency: {settings.EMERGENCY_PHONE}**\n"
    "📞 Or National Emergency: 112\n\n"
    "Do NOT wait — go to the nearest emergency room right now."
)

_EMERGENCY_RESPONSE_HI = (
    "🚨 **आपातकालीन सूचना**\n\n"
    "यह एक गंभीर चिकित्सा स्थिति लगती है। कृपया तुरंत कार्रवाई करें:\n\n"
    f"📞 **सरल हेल्थकेयर आपातकाल: {settings.EMERGENCY_PHONE}**\n"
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
