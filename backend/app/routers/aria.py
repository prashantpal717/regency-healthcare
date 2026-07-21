"""Aria chatbot endpoints — patient-facing AI health companion (v2).

LangGraph + OpenAI endpoints
----------------------------
* ``POST /api/aria/chat``         — single-turn chat (LangGraph + RAG).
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

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.redis_client import get_redis
from app.schemas.aria import (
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
    AriaRescheduleRequest,
    ChatRequest,
    TriageRequest,
    TriageResponse,
)
from app.services import aria_service

router = APIRouter(prefix="/api/aria", tags=["aria"])


# ── LangGraph chat ────────────────────────────────────────────────────────


@router.post("/chat", response_model=AriaChatResponse)
async def chat(body: AriaChatRequest) -> AriaChatResponse:
    """LangGraph-driven chat turn.

    Token budget per call is bounded by ``settings.ARIA_MAX_TOKENS`` plus
    the system prompt + 1200-char retrieved context (≈ 800 tokens total).
    """
    return await aria_service.run_chat(body)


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
    """
    return await aria_service.book_via_aria(db, body, redis)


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
