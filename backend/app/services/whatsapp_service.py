"""Business logic for the Aria-on-WhatsApp Meta Cloud API channel (Phase 1).

Owns everything the ``/api/whatsapp`` router delegates to:
    - the GET webhook-verification handshake,
    - inbound message + delivery-status ingest (idempotent on Meta's
      ``message_id``, never raises on a redelivery),
    - outbound text/template sends against the Graph API.

Vendor-agnostic by the services convention: no FastAPI imports here; the
router translates ``PermissionError`` -> 403 etc. There is deliberately no
``patient_id`` anywhere in this module — Phase 1 is a pure channel/transport
layer, the same shape ``voice_service`` has before a call is matched to a
patient. Phase 2 ("Identity linking") adds a ``whatsapp_links`` table and the
lookups that connect a ``wa_id`` to a ``Patient``; Phase 4 adds the Aria
conversational adapter that actually reads/replies using this transport.

DPDP: raw ``wa_id`` values are never written to logs or to ``audit_logs``
metadata — only a redacted last-4-digits suffix (see :func:`_redact`), the
same minimisation discipline ``voice_service`` applies to caller numbers.

Audit trail: every inbound receipt and outbound send attempt writes an
``audit_logs`` row (see :func:`_audit`), the same direct service-level
pattern ``blood_donor_service``/``lab_qc_service`` use — deliberately *not*
the grievance module's structlog-only gap (``docs/known_issues.md`` §7.3),
which the implementation plan calls out by name as the mistake to avoid here.
``user_id`` is ``None`` on every row: Phase 1 has no authenticated actor (a
Meta webhook delivery or a server-side scheduler call), just like
``AuditMiddleware`` writes ``user_id=None`` for unauthenticated requests.
Delivery-status ticks (sent→delivered→read) in :func:`record_status_update`
are Meta telemetry on an already-audited message, not a new auditable event,
so they stay structlog-only.
"""

from __future__ import annotations

import hmac
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.whatsapp_message import (
    WhatsAppDirection,
    WhatsAppMessage,
    WhatsAppMessageStatus,
    WhatsAppMessageType,
)
from app.schemas.whatsapp import WhatsAppInboundMessage, WhatsAppStatus

log = structlog.get_logger()

_GRAPH_API_BASE = "https://graph.facebook.com"
_SEND_TIMEOUT_SECONDS = 15.0
_DEDUPE_PREFIX = "whatsapp_dedupe"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _redact(wa_id: str) -> str:
    """Last-4-digits-only form for logs — never log a full WhatsApp number."""
    if not wa_id or len(wa_id) <= 4:
        return "***"
    return f"...{wa_id[-4:]}"


def _audit(
    db: AsyncSession,
    *,
    action: str,
    resource_id: uuid.UUID,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Append an append-only ``audit_logs`` row. Caller commits the same txn.

    ``user_id`` is always ``None`` here — see the module docstring.
    """
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=None,
            action=action,
            resource_type="whatsapp_message",
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


# ── GET handshake ─────────────────────────────────────────────────────────────


def verify_subscription(mode: str, verify_token: str, challenge: str) -> str:
    """Validate Meta's webhook-verification GET request and echo the challenge.

    Raises:
        PermissionError: ``mode`` isn't ``"subscribe"``, no
            ``WHATSAPP_WEBHOOK_VERIFY_TOKEN`` is configured, or the presented
            token doesn't match it.
    """
    configured = settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN
    if mode != "subscribe" or not configured or not hmac.compare_digest(verify_token, configured):
        raise PermissionError("WhatsApp webhook verification failed")
    return challenge


# ── Idempotency (Redis dedupe on Meta's message_id) ──────────────────────────


async def claim_message_id(redis: Any, message_id: str) -> bool:
    """Claim a Meta ``message_id`` for webhook-retry dedupe.

    Meta redelivers a webhook event that didn't get a fast 2xx, so the same
    inbound message or status update can arrive more than once. Returns
    ``True`` the first time an id is seen (caller should process it) and
    ``False`` on every later sighting within ``WHATSAPP_DEDUPE_TTL_SECONDS``
    (caller should ack with 200 and skip).

    Race window:
        The in-memory Redis fallback (:class:`app.redis_client._MemoryRedis`,
        used when ``REDIS_URL`` is unset) has no atomic ``SET NX``, so this is
        a check-then-set, not one atomic op — the same accepted tradeoff
        ``booking_identity`` already uses for its Redis-backed checks. The
        ``meta_message_id`` unique constraint on ``whatsapp_messages`` is the
        backstop for inbound messages (see :func:`record_inbound`).
    """
    key = f"{_DEDUPE_PREFIX}:{message_id}"
    if await redis.get(key):
        return False
    await redis.setex(key, settings.WHATSAPP_DEDUPE_TTL_SECONDS, "1")
    return True


# ── Inbound ingest ────────────────────────────────────────────────────────────


async def record_inbound(db: AsyncSession, message: WhatsAppInboundMessage) -> WhatsAppMessage:
    """Persist one inbound message. Idempotent on ``message.id``.

    Phase 1 is a pure transport log — no patient linkage, no auto-reply.
    Phase 2 adds identity matching; Phase 4 adds the conversational adapter
    that actually answers these.
    """
    existing = (
        await db.execute(
            select(WhatsAppMessage).where(WhatsAppMessage.meta_message_id == message.id)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    msg = WhatsAppMessage(
        wa_id=message.from_,
        direction=WhatsAppDirection.inbound.value,
        message_type=message.type or WhatsAppMessageType.unknown.value,
        status=WhatsAppMessageStatus.received.value,
        meta_message_id=message.id,
        body_text=message.extract_text(),
        raw_payload=message.model_dump(mode="json", by_alias=True),
    )
    db.add(msg)
    await db.flush()
    _audit(
        db,
        action="whatsapp.message.inbound",
        resource_id=msg.id,
        metadata={"wa_id_suffix": _redact(msg.wa_id), "message_type": msg.message_type},
    )
    await db.commit()
    await db.refresh(msg)

    log.info(
        "whatsapp_inbound_received",
        message_type=msg.message_type,
        wa_id_suffix=_redact(msg.wa_id),
    )
    return msg


async def record_status_update(
    db: AsyncSession, status_update: WhatsAppStatus
) -> Optional[WhatsAppMessage]:
    """Apply a Meta delivery-status event to the matching outbound row.

    Returns ``None`` (after logging) when no matching row is found, instead
    of raising — Meta's status stream is best-effort telemetry, never a
    reason to fail the webhook ack. Full reconciliation (e.g. retrying
    messages stuck in ``sent``) is a Phase 6 concern.
    """
    msg = (
        await db.execute(
            select(WhatsAppMessage).where(WhatsAppMessage.meta_message_id == status_update.id)
        )
    ).scalar_one_or_none()
    if msg is None:
        log.warning("whatsapp_status_for_unknown_message", status=status_update.status)
        return None

    msg.status = status_update.status
    if status_update.status == WhatsAppMessageStatus.delivered.value:
        msg.delivered_at = _now()
    elif status_update.status == WhatsAppMessageStatus.read.value:
        msg.read_at = _now()
    elif status_update.status == WhatsAppMessageStatus.failed.value and status_update.errors:
        msg.error_detail = "; ".join(
            f"{e.code}: {e.title}" for e in status_update.errors if e.title
        )

    await db.commit()
    await db.refresh(msg)
    log.info(
        "whatsapp_status_update",
        status=msg.status,
        wa_id_suffix=_redact(msg.wa_id),
    )
    return msg


# ── Outbound send (Graph API) ─────────────────────────────────────────────────


def _graph_messages_url() -> str:
    return (
        f"{_GRAPH_API_BASE}/{settings.WHATSAPP_API_VERSION}"
        f"/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    )


async def _post_to_graph(payload: dict[str, Any]) -> dict[str, Any]:
    if not settings.whatsapp_configured:
        raise RuntimeError("WhatsApp outbound send is not configured")
    headers = {"Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}"}
    async with httpx.AsyncClient(timeout=_SEND_TIMEOUT_SECONDS) as client:
        resp = await client.post(_graph_messages_url(), json=payload, headers=headers)
    resp.raise_for_status()
    return resp.json()


async def _record_outbound(
    db: AsyncSession,
    *,
    to: str,
    message_type: str,
    body_text: Optional[str],
    template_name: Optional[str],
    payload: dict[str, Any],
) -> WhatsAppMessage:
    msg = WhatsAppMessage(
        wa_id=to,
        direction=WhatsAppDirection.outbound.value,
        message_type=message_type,
        status=WhatsAppMessageStatus.queued.value,
        template_name=template_name,
        body_text=body_text,
        raw_payload=payload,
    )
    db.add(msg)
    await db.flush()
    return msg


async def _dispatch(
    db: AsyncSession, msg: WhatsAppMessage, payload: dict[str, Any]
) -> WhatsAppMessage:
    """POST to the Graph API and reconcile the outbound row either way.

    A failed send is recorded just as durably as a successful one — the
    offline-first principle ``voice_service`` applies to call analytics
    (always write a row, never drop an attempt silently).
    """
    try:
        result = await _post_to_graph(payload)
    except Exception as exc:
        msg.status = WhatsAppMessageStatus.failed.value
        msg.error_detail = str(exc)[:2000]
        _audit(
            db,
            action="whatsapp.message.outbound",
            resource_id=msg.id,
            metadata={
                "wa_id_suffix": _redact(msg.wa_id),
                "message_type": msg.message_type,
                "status": msg.status,
            },
        )
        await db.commit()
        log.warning(
            "whatsapp_send_failed",
            message_type=msg.message_type,
            wa_id_suffix=_redact(msg.wa_id),
            error=str(exc),
        )
        raise

    sent = (result.get("messages") or [{}])[0]
    msg.status = WhatsAppMessageStatus.sent.value
    msg.meta_message_id = sent.get("id")
    msg.sent_at = _now()
    _audit(
        db,
        action="whatsapp.message.outbound",
        resource_id=msg.id,
        metadata={
            "wa_id_suffix": _redact(msg.wa_id),
            "message_type": msg.message_type,
            "status": msg.status,
        },
    )
    await db.commit()
    await db.refresh(msg)
    log.info(
        "whatsapp_message_sent",
        message_type=msg.message_type,
        wa_id_suffix=_redact(msg.wa_id),
    )
    return msg


async def send_text(db: AsyncSession, to: str, body: str) -> WhatsAppMessage:
    """Send a free-form text message.

    Free-form text only succeeds inside Meta's 24h customer-service session
    window (the contact must have messaged us within the last 24h) — this
    function does not itself enforce that; Phase 4 tracks the window via the
    conversation-state cache before calling this.

    Raises:
        RuntimeError: outbound send isn't configured (missing token/phone id).
        httpx.HTTPStatusError: Meta rejected the request (4xx/5xx).
    """
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": body},
    }
    msg = await _record_outbound(
        db,
        to=to,
        message_type=WhatsAppMessageType.text.value,
        body_text=body,
        template_name=None,
        payload=payload,
    )
    return await _dispatch(db, msg, payload)


async def send_template(
    db: AsyncSession,
    to: str,
    template_name: str,
    language: str = "en",
    components: Optional[list[dict[str, Any]]] = None,
) -> WhatsAppMessage:
    """Send an approved template message (works outside the 24h session window).

    ``components`` is Meta's raw template-variable substitution structure —
    the caller building a specific template (e.g. the Phase 3 no-show
    reminder) owns its shape; this function only transports it.

    Raises:
        RuntimeError: outbound send isn't configured.
        httpx.HTTPStatusError: Meta rejected the request — commonly an
            unapproved template name or a language-code mismatch.
    """
    payload: dict[str, Any] = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": language},
            **({"components": components} if components else {}),
        },
    }
    msg = await _record_outbound(
        db,
        to=to,
        message_type=WhatsAppMessageType.template.value,
        body_text=None,
        template_name=template_name,
        payload=payload,
    )
    return await _dispatch(db, msg, payload)


async def send_interactive_list(
    db: AsyncSession,
    to: str,
    *,
    body_text: str,
    button_text: str,
    rows: list[dict[str, Any]],
    section_title: Optional[str] = None,
) -> WhatsAppMessage:
    """Send a Meta Interactive List message (one tap picks one row).

    ``rows`` is Meta's raw row shape (``id``/``title``/optional
    ``description``) — the caller owns the row ids and their meaning; this
    function only transports them, the same shape-agnostic contract
    ``send_template``'s ``components`` has. Phase 2's "who is this for?"
    identity-disambiguation prompt is the first caller.

    Like :func:`send_text`, only works inside Meta's 24h customer-service
    session window — every current caller sends this in direct reply to an
    inbound message, so the window is always open at call time.

    Raises:
        RuntimeError: outbound send isn't configured.
        httpx.HTTPStatusError: Meta rejected the request.
    """
    payload: dict[str, Any] = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "interactive",
        "interactive": {
            "type": "list",
            "body": {"text": body_text},
            "action": {
                "button": button_text,
                "sections": [
                    {
                        **({"title": section_title} if section_title else {}),
                        "rows": rows,
                    }
                ],
            },
        },
    }
    msg = await _record_outbound(
        db,
        to=to,
        message_type=WhatsAppMessageType.interactive.value,
        body_text=body_text,
        template_name=None,
        payload=payload,
    )
    return await _dispatch(db, msg, payload)


async def send_interactive_buttons(
    db: AsyncSession,
    to: str,
    *,
    body_text: str,
    buttons: list[dict[str, str]],
) -> WhatsAppMessage:
    """Send a Meta Interactive Reply Buttons message (one tap per option).

    ``buttons`` is Meta's raw button shape — each item is ``{"id": ...,
    "title": ...}`` (``title`` capped at Meta's 20-char limit by the
    caller), at most 3 entries (Meta's hard limit on this message type).
    The caller owns the button ids and their meaning; this function only
    transports them, the same shape-agnostic contract :func:`send_template`'s
    ``components`` and :func:`send_interactive_list`'s ``rows`` have. The
    Phase 4 Aria formatting node is the first caller (yes/no-style structured
    choices that don't need a full list picker).

    Like :func:`send_text`, only works inside Meta's 24h customer-service
    session window — callers must confirm the window is open before sending.

    Raises:
        RuntimeError: outbound send isn't configured.
        httpx.HTTPStatusError: Meta rejected the request.
    """
    payload: dict[str, Any] = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "interactive",
        "interactive": {
            "type": "button",
            "body": {"text": body_text},
            "action": {
                "buttons": [
                    {"type": "reply", "reply": {"id": b["id"], "title": b["title"]}}
                    for b in buttons
                ]
            },
        },
    }
    msg = await _record_outbound(
        db,
        to=to,
        message_type=WhatsAppMessageType.interactive.value,
        body_text=body_text,
        template_name=None,
        payload=payload,
    )
    return await _dispatch(db, msg, payload)
