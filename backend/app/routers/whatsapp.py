"""Aria-on-WhatsApp Meta Cloud API webhook (Phase 1 + Phase 2 + Phase 3 + Phase 4).

One endpoint family under ``/api/whatsapp``: the Meta webhook itself. There
is no outbound HTTP endpoint here — ``whatsapp_service.send_text()`` /
``send_template()`` are called directly by other server-side code (the
Phase 3 no-show scheduler, the Phase 4 Aria channel adapter), never exposed
over HTTP, the same internal-only shape ``notification_service`` sends use.

- ``GET /webhook`` — Meta's one-time subscription-verification handshake.
  Echoes ``hub.challenge`` back as plain text (Meta does not expect JSON).
- ``POST /webhook`` — the event ingress. Gated by
  :func:`app.dependencies.require_whatsapp_signature` (HMAC over the raw
  body), not a user JWT — Meta has no user session. Always acks 200 once
  the signature checks out: Meta disables a webhook subscription after
  repeated non-2xx responses, so one bad sub-event must never fail the
  whole delivery for the rest
  (https://developers.facebook.com/docs/graph-api/webhooks/getting-started).
  Every inbound message is first logged as a pure transport row
  (:func:`whatsapp_service.record_inbound`), then handed down a claim
  chain — each stage returns ``True`` when it already gave the contact a
  substantive reply, short-circuiting the rest:
  :func:`whatsapp_identity_service.handle_inbound_identity` (Phase 2) for
  ``wa_id`` → ``Patient`` resolution, opt-in capture, and STOP handling,
  then :func:`whatsapp_noshow_service.handle_inbound_reply` (Phase 3) to
  resolve a confirm/decline/nudge reply against any pending no-show check,
  and finally — only if neither claimed the message —
  :func:`whatsapp_aria_service.handle_inbound_chat` (Phase 4) answers it as
  a free-form FAQ through the shared Aria graph. Kept as separate calls
  rather than one so a failure in any single stage can never hide a
  successfully-logged message from the next stage.

Transport only: validates input, delegates to
:mod:`app.services.whatsapp_service`,
:mod:`app.services.whatsapp_identity_service`,
:mod:`app.services.whatsapp_noshow_service`, and
:mod:`app.services.whatsapp_aria_service`.
"""

from __future__ import annotations

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import require_whatsapp_signature
from app.redis_client import get_redis
from app.schemas.whatsapp import WhatsAppWebhookPayload
from app.services import (
    whatsapp_analytics_service,
    whatsapp_aria_service,
    whatsapp_booking_service,
    whatsapp_identity_service,
    whatsapp_noshow_service,
    whatsapp_service,
)

router = APIRouter(prefix="/api/whatsapp", tags=["whatsapp"])
log = structlog.get_logger()


@router.get("/webhook")
async def verify_webhook(
    hub_mode: str = Query("", alias="hub.mode"),
    hub_verify_token: str = Query("", alias="hub.verify_token"),
    hub_challenge: str = Query("", alias="hub.challenge"),
) -> PlainTextResponse:
    """Meta's subscription-verification handshake. Echoes back the challenge.

    Raises:
        HTTP 403: mode/token mismatch, or no verify token configured.
    """
    try:
        challenge = whatsapp_service.verify_subscription(
            hub_mode, hub_verify_token, hub_challenge
        )
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    return PlainTextResponse(challenge)


@router.post("/webhook", dependencies=[Depends(require_whatsapp_signature)])
async def receive_webhook(
    payload: WhatsAppWebhookPayload,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> dict[str, str]:
    """Ingest one Meta webhook delivery: inbound messages + delivery statuses.

    Dedupe happens before any DB write (:func:`whatsapp_service.claim_message_id`)
    since Meta redelivers a whole payload when a prior delivery didn't get a
    fast 2xx. A status event is keyed on ``id:status`` (not just ``id``) —
    the same message legitimately gets several distinct status events
    (sent, delivered, read) sharing one Meta message id.

    Per-event failures are logged and skipped, never raised, so the rest of
    the payload still processes and Meta still gets its 200.
    """
    for entry in payload.entry:
        for change in entry.changes:
            value = change.value
            # WhatsApp display name of the sender — used by the booking flow to
            # pre-fill the patient name with zero typing. Best-effort; may be absent.
            contact_name = (
                value.contacts[0].profile.name
                if value.contacts and value.contacts[0].profile
                else None
            ) or None
            for message in value.messages:
                if not await whatsapp_service.claim_message_id(redis, message.id):
                    continue
                try:
                    await whatsapp_service.record_inbound(db, message)
                    claimed = await whatsapp_identity_service.handle_inbound_identity(
                        db, redis, message
                    )
                    noshow_claimed = await whatsapp_noshow_service.handle_inbound_reply(db, message)
                    claimed = claimed or noshow_claimed
                    if not claimed:
                        # Booking (button flow) claims bk:* taps + live sessions
                        # before Aria's free-text adapter gets a turn.
                        booking_claimed = await whatsapp_booking_service.handle_inbound_booking(
                            db, redis, message, contact_name
                        )
                        if not booking_claimed:
                            await whatsapp_aria_service.handle_inbound_chat(
                                db, redis, message, contact_name
                            )
                    # Phase 7 — nudge the analytics stitcher. Fire-and-forget:
                    # it spawns a task with its own session and returns
                    # immediately, so the 200 ack Meta needs is never delayed.
                    # If it is skipped (exception above, no running loop), the
                    # periodic sweeper picks the message up regardless.
                    whatsapp_analytics_service.schedule_ingest()
                except Exception:
                    await db.rollback()
                    log.exception("whatsapp_inbound_processing_failed")
            for status_update in value.statuses:
                dedupe_key = f"status:{status_update.id}:{status_update.status}"
                if not await whatsapp_service.claim_message_id(redis, dedupe_key):
                    continue
                try:
                    await whatsapp_service.record_status_update(db, status_update)
                except Exception:
                    await db.rollback()
                    log.exception("whatsapp_status_processing_failed")
    return {"status": "ok"}
