"""Integration tests for the Aria-on-WhatsApp Meta Cloud API webhook (Phase 1).

Covers the GET subscription-verification handshake, POST signature
enforcement (``X-Hub-Signature-256``), inbound-message idempotency, delivery
status updates, and the ``audit_logs`` trail the implementation plan
mandates for every inbound/outbound message (see the module docstring in
``app.services.whatsapp_service``).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid

import pytest
from sqlalchemy import select

from app.dependencies import settings as dep_settings
from app.models.audit_log import AuditLog
from app.models.whatsapp_message import WhatsAppMessage

_APP_SECRET = "test_whatsapp_app_secret"
_VERIFY_TOKEN = "test_verify_token"


@pytest.fixture(autouse=True)
def _whatsapp_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure the webhook app secret + verify token on the shared settings singleton."""
    monkeypatch.setattr(dep_settings, "WHATSAPP_APP_SECRET", _APP_SECRET, raising=False)
    monkeypatch.setattr(dep_settings, "WHATSAPP_WEBHOOK_VERIFY_TOKEN", _VERIFY_TOKEN, raising=False)


def _signed_body(payload: dict) -> tuple[bytes, dict[str, str]]:
    """Serialise ``payload`` once and sign those exact bytes.

    Signing must happen over the same bytes the client transmits — using
    httpx's ``json=`` shortcut would re-serialise independently of what we
    signed, so we build the raw body ourselves via ``content=``.
    """
    body = json.dumps(payload).encode("utf-8")
    digest = hmac.new(_APP_SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return body, {"X-Hub-Signature-256": f"sha256={digest}", "Content-Type": "application/json"}


def _inbound_payload(message_id: str, wa_id: str = "919812345678", text: str = "Hi Aria") -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_ID",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "contacts": [{"wa_id": wa_id}],
                            "messages": [
                                {
                                    "id": message_id,
                                    "from": wa_id,
                                    "timestamp": "1700000000",
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def _status_payload(message_id: str, status_value: str, wa_id: str = "919812345678") -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_ID",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "statuses": [
                                {
                                    "id": message_id,
                                    "status": status_value,
                                    "timestamp": "1700000001",
                                    "recipient_id": wa_id,
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


# ── GET handshake ────────────────────────────────────────────────────────────


async def test_verify_webhook_success(client) -> None:
    r = await client.get(
        "/api/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": _VERIFY_TOKEN, "hub.challenge": "ping123"},
    )
    assert r.status_code == 200
    assert r.text == "ping123"


async def test_verify_webhook_bad_token_is_403(client) -> None:
    r = await client.get(
        "/api/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "ping123"},
    )
    assert r.status_code == 403


async def test_verify_webhook_unconfigured_is_403(client, monkeypatch) -> None:
    monkeypatch.setattr(dep_settings, "WHATSAPP_WEBHOOK_VERIFY_TOKEN", "", raising=False)
    r = await client.get(
        "/api/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "ping123"},
    )
    assert r.status_code == 403


# ── POST signature enforcement ───────────────────────────────────────────────


async def test_webhook_post_missing_signature_is_401(client) -> None:
    body, _ = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}"))
    r = await client.post(
        "/api/whatsapp/webhook", content=body, headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 401


async def test_webhook_post_invalid_signature_is_401(client) -> None:
    body, headers = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}"))
    headers["X-Hub-Signature-256"] = "sha256=" + "0" * 64
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 401


async def test_webhook_post_fails_closed_when_unconfigured(client, monkeypatch) -> None:
    monkeypatch.setattr(dep_settings, "WHATSAPP_APP_SECRET", "", raising=False)
    body, headers = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 503


# ── Inbound ingest + idempotency + audit trail ───────────────────────────────


async def test_inbound_message_persisted_and_audited(client, db) -> None:
    message_id = f"wamid.{uuid.uuid4().hex}"
    body, headers = _signed_body(_inbound_payload(message_id, wa_id="919812345678", text="Hi Aria"))

    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    msg = (
        await db.execute(select(WhatsAppMessage).where(WhatsAppMessage.meta_message_id == message_id))
    ).scalar_one()
    assert msg.direction == "inbound"
    assert msg.wa_id == "919812345678"
    assert msg.body_text == "Hi Aria"
    assert msg.status == "received"

    audit = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.resource_id == msg.id, AuditLog.action == "whatsapp.message.inbound"
            )
        )
    ).scalar_one()
    assert audit.user_id is None
    assert audit.resource_type == "whatsapp_message"
    # DPDP: only a redacted suffix in audit metadata, never the full wa_id.
    assert audit.metadata_["wa_id_suffix"] == "...5678"
    assert "919812345678" not in json.dumps(audit.metadata_)


async def test_inbound_message_redelivery_is_idempotent(client, db) -> None:
    message_id = f"wamid.{uuid.uuid4().hex}"
    body, headers = _signed_body(_inbound_payload(message_id))

    r1 = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r1.status_code == 200
    # Redelivery: Meta retries on anything but a fast 2xx, so the exact same
    # payload (same message id) can legitimately arrive again.
    r2 = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r2.status_code == 200

    rows = (
        await db.execute(select(WhatsAppMessage).where(WhatsAppMessage.meta_message_id == message_id))
    ).scalars().all()
    assert len(rows) == 1

    audits = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.resource_id == rows[0].id, AuditLog.action == "whatsapp.message.inbound"
            )
        )
    ).scalars().all()
    assert len(audits) == 1


# ── Delivery status updates ───────────────────────────────────────────────────


async def test_status_update_applies_to_outbound_message(client, db) -> None:
    from app.models.whatsapp_message import WhatsAppDirection, WhatsAppMessageStatus, WhatsAppMessageType

    message_id = f"wamid.{uuid.uuid4().hex}"
    outbound = WhatsAppMessage(
        wa_id="919812345678",
        direction=WhatsAppDirection.outbound.value,
        message_type=WhatsAppMessageType.text.value,
        status=WhatsAppMessageStatus.sent.value,
        meta_message_id=message_id,
        body_text="Your appointment is confirmed",
        raw_payload={},
    )
    db.add(outbound)
    await db.flush()
    await db.commit()

    body, headers = _signed_body(_status_payload(message_id, "delivered"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    await db.refresh(outbound)
    assert outbound.status == "delivered"
    assert outbound.delivered_at is not None

    # Status ticks are Meta telemetry on an already-audited message, not a
    # new auditable event — no extra audit_logs row for this update.
    audits = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.resource_id == outbound.id, AuditLog.action == "whatsapp.message.outbound"
            )
        )
    ).scalars().all()
    assert len(audits) == 0


async def test_status_update_for_unknown_message_is_noop(client) -> None:
    body, headers = _signed_body(_status_payload(f"wamid.{uuid.uuid4().hex}", "delivered"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200


async def test_status_update_dedupe_is_keyed_on_id_and_status(client, db) -> None:
    """Same Meta message id legitimately produces several distinct status events."""
    from app.models.whatsapp_message import WhatsAppDirection, WhatsAppMessageStatus, WhatsAppMessageType

    message_id = f"wamid.{uuid.uuid4().hex}"
    outbound = WhatsAppMessage(
        wa_id="919812345678",
        direction=WhatsAppDirection.outbound.value,
        message_type=WhatsAppMessageType.text.value,
        status=WhatsAppMessageStatus.sent.value,
        meta_message_id=message_id,
        body_text="Reminder",
        raw_payload={},
    )
    db.add(outbound)
    await db.flush()
    await db.commit()

    sent_body, sent_headers = _signed_body(_status_payload(message_id, "sent"))
    delivered_body, delivered_headers = _signed_body(_status_payload(message_id, "delivered"))

    assert (await client.post("/api/whatsapp/webhook", content=sent_body, headers=sent_headers)).status_code == 200
    assert (
        await client.post("/api/whatsapp/webhook", content=delivered_body, headers=delivered_headers)
    ).status_code == 200

    await db.refresh(outbound)
    # The "delivered" event must not have been swallowed as a duplicate of "sent".
    assert outbound.status == "delivered"
    assert outbound.delivered_at is not None
