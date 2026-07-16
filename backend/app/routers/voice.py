"""Aria-Voice Command Centre API.

Two endpoint families under ``/api/voice``:

1. **Internal ingest** (``/calls/start``, ``/calls/{sid}/turn``, ``/calls/{sid}/end``,
   ``/health/heartbeat``) — written to by the Aria-Voice sidecar process, not
   by a browser. Authenticated with a shared secret
   (:func:`require_voice_ingest_secret`), not a user JWT, because the voicebot
   has no user session. Idempotent on ``call_sid``.

2. **Dashboard reads** (``/calls``, ``/calls/{id}``, ``/analytics/overview``,
   ``/health``, ``/live``, ``/live/stream``) — role-gated to ``command_centre``
   / ``admin`` via :func:`get_current_command_centre`.

Transport only: validates input, calls :mod:`app.services.voice_service`, maps
``LookupError`` → 404. The live stream reuses the in-process SSE broker
(:mod:`app.services.queue_events`) the OPD tracker already uses.

DPDP: no raw caller number is accepted-and-stored — the start endpoint masks +
hashes it server-side (see the service layer).
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from jose import JWTError, jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.dependencies import (
    CurrentUser,
    get_current_command_centre,
    require_voice_ingest_secret,
)
from app.schemas.opd_booking import OpdBookingResponse
from app.schemas.voice import (
    IngestAck,
    VoiceAppointmentOut,
    VoiceAppointmentsOut,
    VoiceCancelIn,
    VoiceOpdBookIn,
    VoiceAgentHealthIn,
    VoiceAnalyticsOverview,
    VoiceCallDetail,
    VoiceCallEndIn,
    VoiceCallListOut,
    VoiceCallStartIn,
    VoiceCallSummary,
    VoiceHealthOut,
    VoicePatientLookupOut,
    VoiceTurnIn,
)
from app.services import queue_events, voice_service

router = APIRouter(prefix="/api/voice", tags=["voice"])
log = structlog.get_logger()

_SSE_KEEPALIVE_SECONDS = 20


# ── Internal ingest (sidecar → portal; shared-secret auth) ───────────────────


@router.post(
    "/calls/start",
    response_model=IngestAck,
    dependencies=[Depends(require_voice_ingest_secret)],
)
async def ingest_call_start(
    body: VoiceCallStartIn,
    db: AsyncSession = Depends(get_db),
) -> IngestAck:
    """Register a new (or return an existing) call leg. Idempotent on ``call_sid``.

    Auth: shared secret (``X-Voice-Ingest-Secret``). DPDP: the optional
    ``caller_number`` is masked + hashed server-side and never persisted raw.
    """
    call = await voice_service.record_call_start(db, body)
    return IngestAck(id=call.id, call_sid=call.call_sid)


@router.post(
    "/calls/{call_sid}/turn",
    response_model=IngestAck,
    dependencies=[Depends(require_voice_ingest_secret)],
)
async def ingest_call_turn(
    call_sid: str,
    body: VoiceTurnIn,
    db: AsyncSession = Depends(get_db),
) -> IngestAck:
    """Append one transcript turn (+ optional per-turn latency metrics).

    Raises:
        HTTP 404: ``call_sid`` was never started.
    """
    try:
        turn = await voice_service.record_turn(db, call_sid, body)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return IngestAck(id=turn.id, call_sid=call_sid)


@router.post(
    "/calls/{call_sid}/end",
    response_model=IngestAck,
    dependencies=[Depends(require_voice_ingest_secret)],
)
async def ingest_call_end(
    call_sid: str,
    body: VoiceCallEndIn,
    db: AsyncSession = Depends(get_db),
) -> IngestAck:
    """Close a call, derive duration, and seed the pending analytics row.

    Raises:
        HTTP 404: ``call_sid`` was never started.
    """
    try:
        call = await voice_service.record_call_end(db, call_sid, body)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return IngestAck(id=call.id, call_sid=call.call_sid)


@router.get(
    "/patient-lookup",
    response_model=VoicePatientLookupOut,
    dependencies=[Depends(require_voice_ingest_secret)],
)
async def patient_lookup(
    phone: str = Query(..., min_length=7, max_length=20),
    db: AsyncSession = Depends(get_db),
) -> VoicePatientLookupOut:
    """Registered-caller check for the voice booking flow.

    Auth: shared secret (``X-Voice-Ingest-Secret``) — internal sidecar hop,
    never a browser. DPDP minimisation: the response carries only a boolean
    and a first name; the phone itself is neither logged nor persisted here.
    """
    data = await voice_service.lookup_patient_by_phone(db, phone)
    return VoicePatientLookupOut(**data)


@router.get(
    "/appointments",
    response_model=VoiceAppointmentsOut,
    dependencies=[Depends(require_voice_ingest_secret)],
)
async def voice_list_appointments(
    phone: str = Query(..., min_length=7, max_length=20),
    db: AsyncSession = Depends(get_db),
) -> VoiceAppointmentsOut:
    """Caller's own upcoming appointments (voice self-service).

    Auth: shared secret (internal sidecar hop); ownership by caller phone —
    the same trust model as voice booking. Speech-ready projection only.
    """
    rows = await voice_service.list_appointments_by_phone(db, phone)
    return VoiceAppointmentsOut(appointments=[VoiceAppointmentOut(**r) for r in rows])


@router.post(
    "/appointments/{appointment_id}/cancel",
    response_model=IngestAck,
    dependencies=[Depends(require_voice_ingest_secret)],
)
async def voice_cancel_appointment(
    appointment_id: UUID,
    body: VoiceCancelIn,
    db: AsyncSession = Depends(get_db),
) -> IngestAck:
    """Cancel one of the caller's own appointments.

    The caller's spoken confirmation upstream is the HITL gate. Ownership is
    enforced server-side; a foreign or unknown id 404s identically so the
    endpoint cannot probe other patients' bookings.

    Raises:
        HTTP 404: unknown id or not owned by this phone.
        HTTP 409: already cancelled.
    """
    try:
        await voice_service.cancel_appointment_by_phone(db, body.phone, appointment_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return IngestAck(id=appointment_id)


@router.post(
    "/booking/opd",
    response_model=OpdBookingResponse,
    dependencies=[Depends(require_voice_ingest_secret)],
)
async def voice_book_opd_token(
    body: VoiceOpdBookIn,
    db: AsyncSession = Depends(get_db),
) -> OpdBookingResponse:
    """Issue an OPD queue token for the Aria-Voice booking flow.

    Auth: shared secret (internal sidecar hop). Same service call and
    guest-identity model as the WhatsApp flow (`_book_opd_token`): the
    caller's phone is the identity, the spoken confirmation upstream is the
    HITL gate. OPD is token-based first-come-first-serve — this returns a
    token number + queue position + ETA, never a fixed slot time.

    Family-member bookings: when ``patient_id`` is set (picked from this
    phone's ``/patient-lookup`` roster) it is re-validated against the phone
    server-side — the sidecar can never book onto a Patient the caller's
    number doesn't own.

    Raises:
        HTTP 404: unknown session. HTTP 409: session full / booking-guard
        rejection (overlap, no-show block, active cap). HTTP 400: closed
        session, missing guest data, or a patient_id not on this phone.
    """
    from app.services import booking_guard, booking_identity, opd_booking_service

    try:
        member_id = None
        if body.patient_id is not None:
            member = await booking_identity.resolve_online_patient(
                db,
                phone=body.patient_phone,
                patient_id=body.patient_id,
                new_patient_name=None,
                new_patient_dob=None,
            )
            member_id = member.id
        result = await opd_booking_service.book_opd_token(
            db,
            body.session_id,
            patient_id=member_id,
            patient_name=body.patient_name,
            patient_phone=body.patient_phone,
            chief_complaint=body.chief_complaint,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except (
        booking_guard.OverlapError,
        booking_guard.NoShowBlockError,
        booking_guard.ActiveCapError,
    ) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return OpdBookingResponse.model_validate(result)


@router.post(
    "/health/heartbeat",
    response_model=IngestAck,
    dependencies=[Depends(require_voice_ingest_secret)],
)
async def ingest_health(
    body: VoiceAgentHealthIn,
    db: AsyncSession = Depends(get_db),
) -> IngestAck:
    """Record one agent-health snapshot (Sarvam latency, Exotel, local telemetry)."""
    snap = await voice_service.record_health(db, body)
    return IngestAck(id=snap.id)


# ── Dashboard reads (role-gated: command_centre / admin) ─────────────────────


@router.get("/calls", response_model=VoiceCallListOut)
async def list_calls(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    status_: str | None = Query(None, alias="status"),
    outcome: str | None = None,
    language: str | None = None,
    department: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    user: CurrentUser = Depends(get_current_command_centre),
    db: AsyncSession = Depends(get_db),
) -> VoiceCallListOut:
    """Paginated, filtered call history (newest first)."""
    rows, total = await voice_service.list_calls(
        db,
        page=page,
        page_size=page_size,
        status=status_,
        outcome=outcome,
        language=language,
        department=department,
        since=since,
        until=until,
    )
    return VoiceCallListOut(
        items=[VoiceCallSummary.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/live", response_model=list[VoiceCallSummary])
async def list_live_calls(
    user: CurrentUser = Depends(get_current_command_centre),
    db: AsyncSession = Depends(get_db),
) -> list[VoiceCallSummary]:
    """Snapshot of currently-active calls (the Live Monitor's initial paint)."""
    rows = await voice_service.live_calls(db)
    return [VoiceCallSummary.model_validate(r) for r in rows]


@router.get("/analytics/overview", response_model=VoiceAnalyticsOverview)
async def analytics_overview(
    window_days: int = Query(7, ge=1, le=90),
    user: CurrentUser = Depends(get_current_command_centre),
    db: AsyncSession = Depends(get_db),
) -> VoiceAnalyticsOverview:
    """KPIs + chart series computed from real call rows over ``window_days``."""
    data = await voice_service.analytics_overview(db, window_days)
    return VoiceAnalyticsOverview.model_validate(data)


@router.get("/health", response_model=VoiceHealthOut)
async def agent_health(
    user: CurrentUser = Depends(get_current_command_centre),
    db: AsyncSession = Depends(get_db),
) -> VoiceHealthOut:
    """Latest agent-health snapshot + derived latency/error/heartbeat alerts."""
    data = await voice_service.current_health(db)
    return VoiceHealthOut.model_validate(data)


@router.get("/calls/{call_id}", response_model=VoiceCallDetail)
async def get_call(
    call_id: UUID,
    user: CurrentUser = Depends(get_current_command_centre),
    db: AsyncSession = Depends(get_db),
) -> VoiceCallDetail:
    """Per-call drill-down: summary + full transcript + post-call analytics.

    Raises:
        HTTP 404: Unknown call id.
    """
    try:
        call = await voice_service.get_call_detail(db, call_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return VoiceCallDetail.model_validate(call)


@router.get("/live/stream")
async def live_stream(token: str = Query(...)) -> StreamingResponse:
    """SSE stream of live call events (``call_started`` / ``turn`` / ``call_ended``).

    Auth:
        The browser's native ``EventSource`` cannot send an ``Authorization``
        header, so the JWT is passed as a ``?token=`` query param and validated
        here. Only ``command_centre`` / ``admin`` may subscribe — the stream
        carries transcript text, which is access-controlled like patient data.

    Framing:
        Standard SSE (``data: {json}\\n\\n``) with a ``: keepalive`` comment every
        20s so idle proxies don't drop the connection. On disconnect the broker
        subscription is cleaned up in :func:`queue_events.subscribe`'s finally.

    Raises:
        HTTP 401: Missing/invalid token or insufficient role.
    """
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from exc
    if payload.get("role") not in ("command_centre", "admin"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Command Centre access only")

    async def event_gen():
        yield ": connected\n\n"
        subscription = queue_events.subscribe(voice_service.LIVE_CHANNEL)
        try:
            while True:
                try:
                    event = await asyncio.wait_for(
                        subscription.__anext__(), timeout=_SSE_KEEPALIVE_SECONDS
                    )
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                yield f"data: {json.dumps(event)}\n\n"
        except asyncio.CancelledError:
            raise
        finally:
            await subscription.aclose()

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
