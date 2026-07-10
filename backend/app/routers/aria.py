"""Aria chatbot endpoints — patient-facing AI health companion (v2).

New LangGraph + OpenAI endpoints
--------------------------------
* ``POST /api/aria/chat``         — single-turn chat (LangGraph + RAG + optional TTS).
* ``POST /api/aria/transcribe``   — Whisper STT for voice messages.
* ``GET  /api/aria/health``       — readiness probe (chunk count + model).

In-chat booking flow (Aria appointment workflow)
------------------------------------------------
* ``POST /api/aria/booking/search``  — narrow doctor list for the picker.
* ``GET  /api/aria/booking/slots``   — slots for ``doctor_id + date``.
* ``POST /api/aria/booking/confirm`` — final book (creates a guest patient
  if the user isn't logged in; honours DPDP consent flag).
* ``POST /api/aria/booking/lookup``     — a patient's own active bookings, by phone.
* ``POST /api/aria/booking/cancel``     — cancel one of them.
* ``POST /api/aria/booking/reschedule`` — cancel + rebook against a new slot/session.
* ``POST /api/aria/booking/converse``   — one LLM-driven `gathering` turn (Phase 5).
* ``GET  /api/aria/booking/history``    — patient's last-booked doctor (personalization).

Legacy endpoints (kept for backwards compatibility)
---------------------------------------------------
* ``POST /api/aria/chat-stream``   — Anthropic SSE stream used by the old
  AriaWidget; will be removed once the new frontend lands fully.
* ``POST /api/aria/triage``        — rule-based symptom router.

Routers are thin — business logic lives in :mod:`app.services.aria_service`.
"""

from __future__ import annotations

from datetime import date as date_cls
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.redis_client import get_redis
from app.schemas.aria import (
    AriaBookingAvailableDate,
    AriaBookingAvailableDatesResponse,
    AriaBookingConverseRequest,
    AriaBookingConverseResponse,
    AriaBookingRequest,
    AriaBookingResponse,
    AriaBookingSearchRequest,
    AriaBookingSearchResponse,
    AriaBookingSlotsResponse,
    AriaCancelRequest,
    AriaChatRequest,
    AriaChatResponse,
    AriaHealthResponse,
    AriaManagedAppointment,
    AriaManageLookupRequest,
    AriaManageLookupResponse,
    AriaPatientHistoryResponse,
    AriaRescheduleRequest,
    AriaTranscribeResponse,
    BookingExtractRequest,
    BookingExtractResponse,
    ChatRequest,
    TriageRequest,
    TriageResponse,
)
from app.aria import booking_voice
from app.services import aria_service

router = APIRouter(prefix="/api/aria", tags=["aria"])


# ── New LangGraph chat ────────────────────────────────────────────────────


@router.post("/chat", response_model=AriaChatResponse)
async def chat(body: AriaChatRequest) -> AriaChatResponse:
    """LangGraph-driven chat turn with optional TTS.

    Token budget per call is bounded by ``settings.ARIA_MAX_TOKENS`` plus
    the system prompt + 1200-char retrieved context (≈ 800 tokens total).
    Voice synthesis runs only when ``voice_response=True`` and adds a
    base64 MP3 payload to the response envelope.
    """
    return await aria_service.run_chat(body)


@router.post("/transcribe", response_model=AriaTranscribeResponse)
async def transcribe(audio: UploadFile = File(...)) -> AriaTranscribeResponse:
    """Whisper STT for the voice-input mic button.

    Limits: payload ≤ 5 MB, MIME type must look like audio. Errors return
    an empty transcript rather than a 4xx so the chat UI can degrade
    silently and prompt the user to type instead.
    """
    if not (audio.content_type or "").startswith("audio"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Audio file required")

    raw = await audio.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Audio > 5 MB")

    text = await aria_service.transcribe_audio(raw, audio.filename or "voice.webm")
    return AriaTranscribeResponse(text=text)


@router.get("/health", response_model=AriaHealthResponse)
async def health() -> AriaHealthResponse:
    """Aria readiness probe — chunk count, configured model, OpenAI flag."""
    return AriaHealthResponse(**aria_service.health_payload())


# ── In-chat booking flow ──────────────────────────────────────────────────


@router.post("/booking/search", response_model=AriaBookingSearchResponse)
async def booking_search(
    body: AriaBookingSearchRequest,
    db: AsyncSession = Depends(get_db),
) -> AriaBookingSearchResponse:
    """Return up to 6 doctor options narrowed by specialty / city / query."""
    doctors = await aria_service.search_doctors_for_aria(
        db,
        specialty=body.specialty,
        city=body.city,
        query=body.query,
    )
    return AriaBookingSearchResponse(doctors=doctors)


@router.get("/booking/slots", response_model=AriaBookingSlotsResponse)
async def booking_slots(
    doctor_id: UUID = Query(...),
    slot_date: date_cls = Query(..., alias="date"),
    db: AsyncSession = Depends(get_db),
) -> AriaBookingSlotsResponse:
    """List bookable slots for a given doctor + date inside the Aria chat."""
    slots = await aria_service.list_slots_for_aria(db, doctor_id, slot_date)
    return AriaBookingSlotsResponse(
        doctor_id=doctor_id,
        date=str(slot_date),
        slots=slots,
    )


@router.get("/booking/available-dates", response_model=AriaBookingAvailableDatesResponse)
async def booking_available_dates(
    doctor_id: UUID = Query(...),
    days: int = Query(14, ge=1, le=60),
    db: AsyncSession = Depends(get_db),
) -> AriaBookingAvailableDatesResponse:
    """List the next ``days`` days where the doctor has at least one
    bookable slot, with weekday name + slot count.

    Powers the voice-booking date picker. Without this, the patient has
    to guess dates (Monday? Tuesday?) and the panel says "no slots"
    until they hit a working day. With it, the panel renders only the
    actual working days as tappable chips.
    """
    rows = await aria_service.list_available_dates_for_aria(db, doctor_id, days)
    return AriaBookingAvailableDatesResponse(
        doctor_id=doctor_id,
        dates=[AriaBookingAvailableDate(**r) for r in rows],
    )


@router.post("/booking/confirm", response_model=AriaBookingResponse)
async def booking_confirm(
    body: AriaBookingRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> AriaBookingResponse:
    """Confirm a slot. Creates a guest patient if the phone is new.

    DPDP gate: rejects the call when ``consent_given`` is false; the
    response body carries the localised consent prompt so the frontend can
    re-render the consent dialog rather than show an error.

    ``redis`` is only consulted when ``appt_source == "voice"`` (Phase 3),
    to check the phone was OTP-verified via ``POST /api/appointments/identify``
    first — the chat channel never touches it.
    """
    return await aria_service.book_via_aria(db, body, redis)


@router.post("/booking/extract", response_model=BookingExtractResponse)
async def booking_extract(
    body: BookingExtractRequest,
    db: AsyncSession = Depends(get_db),
) -> BookingExtractResponse:
    """Extract a single booking slot from a raw voice utterance.

    Called once per turn by the frontend ``useVoiceBooking`` state
    machine. Stateless — the conversation state lives on the client; we
    just answer "given this text and the field I'm filling, what's the
    canonical value?". See ``app/aria/booking_voice.py`` for the per-
    field logic.

    Used by the voice-driven booking pipeline introduced in M19 so
    semi-literate patients can complete an appointment booking via
    conversation only, without filling any form.
    """
    try:
        result = await booking_voice.extract(
            field=body.field,
            text=body.text,
            locale=body.locale,
            db=db,
            candidates=body.candidates,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return BookingExtractResponse.model_validate(result)


# ── Manage booking — reschedule/cancel (Phase 2) ──────────────────────────


@router.post("/booking/lookup", response_model=AriaManageLookupResponse)
async def booking_lookup(
    body: AriaManageLookupRequest,
    db: AsyncSession = Depends(get_db),
) -> AriaManageLookupResponse:
    """Active appointments for the patient(s) under this phone.

    No JWT required — Aria's guest patients have none. The phone is the
    identity anchor, same as the rest of the booking facade.
    """
    rows = await aria_service.find_appointments_for_management(
        db, phone=body.phone, booking_reference=body.booking_reference,
    )
    return AriaManageLookupResponse(
        appointments=[AriaManagedAppointment(**r) for r in rows],
    )


@router.post("/booking/cancel", response_model=AriaBookingResponse)
async def booking_cancel(
    body: AriaCancelRequest,
    db: AsyncSession = Depends(get_db),
) -> AriaBookingResponse:
    """Cancel one of the patient's own active appointments."""
    return await aria_service.cancel_via_aria(db, body.appointment_id, body.reason, body.language)


@router.post("/booking/reschedule", response_model=AriaBookingResponse)
async def booking_reschedule(
    body: AriaRescheduleRequest,
    db: AsyncSession = Depends(get_db),
) -> AriaBookingResponse:
    """Cancel + rebook against a new slot/session in one call."""
    return await aria_service.reschedule_via_aria(db, body)


# ── Intelligent voice booking — the `gathering` turn (Phase 5) ────────────


@router.post("/booking/converse", response_model=AriaBookingConverseResponse)
async def booking_converse(
    body: AriaBookingConverseRequest,
    db: AsyncSession = Depends(get_db),
) -> AriaBookingConverseResponse:
    """One turn of the LLM-driven `gathering` step.

    Replaces the one-field-per-turn wizard feel with a single call that
    understands whatever a natural utterance volunteers ("cardiologist in
    Kanpur tomorrow between 9 and 10"). See ``aria_service.converse_for_aria``
    for the deterministic orchestration around the LLM extraction.
    """
    return await aria_service.converse_for_aria(db, body)


@router.get("/booking/history", response_model=AriaPatientHistoryResponse)
async def booking_history(
    patient_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
) -> AriaPatientHistoryResponse:
    """Powers the `greeting_repeat` personalization step — "book with
    Dr. Gupta again?" — once voice identity resolves."""
    return await aria_service.patient_history_for_aria(db, patient_id)


# ── Legacy endpoints (deprecated; kept for the doctor portal) ─────────────


@router.post("/chat-stream")
async def chat_stream(body: ChatRequest) -> StreamingResponse:
    """Legacy SSE streaming endpoint — kept for the old AriaWidget."""
    messages = [m.model_dump() for m in body.messages]
    return StreamingResponse(
        aria_service.chat_stream(messages, body.language, body.session_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/triage", response_model=TriageResponse)
async def triage(
    body: TriageRequest,
    db: AsyncSession = Depends(get_db),
) -> TriageResponse:
    """Rule-based symptom router used by the doctor portal's pre-OPD widget."""
    result = await aria_service.run_triage(body.symptoms, body.language, db)
    return TriageResponse.model_validate(result)
