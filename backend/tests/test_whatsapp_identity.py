"""Integration tests for Aria-on-WhatsApp identity linking + opt-in (Phase 2).

Covers auto-linking a single-patient phone, disambiguating a multi-patient
phone via a Meta Interactive List, rejecting an out-of-roster disambiguation
reply (the top-risk mitigation called out in
``app.services.whatsapp_identity_service``'s module docstring), STOP/"बंद
करें" opt-out, and idempotency of both the link and the opt-in consent row.

Outbound sends are exercised end-to-end except for the actual Graph API call,
which is monkeypatched at ``whatsapp_service._post_to_graph`` — the same
network-avoidance strategy used throughout this test suite, with no new
mocking dependency.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import settings as dep_settings
from app.models.audit_log import AuditLog
from app.models.consent import Consent
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.models.whatsapp_link import WhatsAppLink, WhatsAppLinkMethod
from app.models.whatsapp_message import WhatsAppMessage
from app.services import whatsapp_identity_service, whatsapp_service

_APP_SECRET = "test_whatsapp_app_secret"


@pytest.fixture(autouse=True)
def _whatsapp_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure the webhook app secret so signed test requests verify."""
    monkeypatch.setattr(dep_settings, "WHATSAPP_APP_SECRET", _APP_SECRET, raising=False)


@pytest.fixture(autouse=True)
def _mock_graph_send(monkeypatch: pytest.MonkeyPatch) -> None:
    """Avoid real network calls: every outbound send "succeeds" against a fake Graph API."""

    async def _fake_post_to_graph(payload: dict) -> dict:
        return {"messages": [{"id": f"wamid.mock.{uuid.uuid4().hex}"}]}

    monkeypatch.setattr(whatsapp_service, "_post_to_graph", _fake_post_to_graph)


def _signed_body(payload: dict) -> tuple[bytes, dict[str, str]]:
    body = json.dumps(payload).encode("utf-8")
    digest = hmac.new(_APP_SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return body, {"X-Hub-Signature-256": f"sha256={digest}", "Content-Type": "application/json"}


def _inbound_payload(message_id: str, wa_id: str, text: str) -> dict:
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


def _interactive_list_reply_payload(
    message_id: str, wa_id: str, row_id: str, row_title: str = "Patient"
) -> dict:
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
                                    "type": "interactive",
                                    "interactive": {
                                        "type": "list_reply",
                                        "list_reply": {"id": row_id, "title": row_title},
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


async def _make_patient(db: AsyncSession, *, mobile: str, full_name: str) -> tuple[Patient, User]:
    """Look up or create the ``User`` for ``mobile``, then add a ``Patient`` under it.

    Reuses an existing user row for a repeated ``mobile`` so multiple calls
    build a multi-patient roster under one number, the same shape
    ``booking_identity.roster()`` resolves against.
    """
    user = (await db.execute(select(User).where(User.mobile == mobile))).scalar_one_or_none()
    if user is None:
        user = User(mobile=mobile, role=UserRole.patient, is_active=True)
        db.add(user)
        await db.flush()

    patient = Patient(user_id=user.id, full_name=full_name, ai_health_score=75, ai_score_delta=0)
    db.add(patient)
    await db.flush()
    return patient, user


# ── Auto-link (single patient under the number) ─────────────────────────────


async def test_auto_link_single_patient(client, db: AsyncSession) -> None:
    wa_id = "919812345601"
    await _make_patient(db, mobile="9812345601", full_name="Asha Singh")

    body, headers = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "Hi"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    link = (await db.execute(select(WhatsAppLink).where(WhatsAppLink.wa_id == wa_id))).scalar_one()
    assert link.link_method == WhatsAppLinkMethod.auto_verified_phone.value

    patient = (
        await db.execute(select(Patient).where(Patient.full_name == "Asha Singh"))
    ).scalar_one()
    consent = (
        await db.execute(
            select(Consent).where(
                Consent.patient_id == patient.id, Consent.purpose == "whatsapp_optin"
            )
        )
    ).scalar_one()
    assert consent.is_active is True
    assert consent.version == dep_settings.WHATSAPP_OPTIN_POLICY_VERSION

    actions = (
        await db.execute(
            select(AuditLog.action).where(
                AuditLog.resource_type.in_(["whatsapp_link", "consent"])
            )
        )
    ).scalars().all()
    assert "whatsapp.identity.linked" in actions
    assert "whatsapp.optin.granted" in actions

    # Silent on auto-link itself — Phase 4's Aria adapter answers the
    # underlying "Hi" instead, so exactly one reply still goes out.
    outbound = (
        await db.execute(
            select(WhatsAppMessage).where(
                WhatsAppMessage.wa_id == wa_id, WhatsAppMessage.direction == "outbound"
            )
        )
    ).scalars().all()
    assert len(outbound) == 1
    assert outbound[0].message_type == "text"


async def test_unregistered_phone_creates_no_link(client, db: AsyncSession) -> None:
    wa_id = "919812345609"
    body, headers = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "Hi"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    links = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.wa_id == wa_id))
    ).scalars().all()
    assert links == []


async def test_repeat_message_does_not_duplicate_link_or_consent(client, db: AsyncSession) -> None:
    wa_id = "919812345610"
    await _make_patient(db, mobile="9812345610", full_name="Patient H")

    body1, headers1 = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "Hi"))
    assert (await client.post("/api/whatsapp/webhook", content=body1, headers=headers1)).status_code == 200

    body2, headers2 = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "Hi again"))
    assert (await client.post("/api/whatsapp/webhook", content=body2, headers=headers2)).status_code == 200

    links = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.wa_id == wa_id))
    ).scalars().all()
    assert len(links) == 1

    consents = (
        await db.execute(select(Consent).where(Consent.purpose == "whatsapp_optin"))
    ).scalars().all()
    assert len(consents) == 1


# ── Disambiguation (multiple patients under the number) ─────────────────────


async def test_multiple_patients_sends_disambiguation_prompt(client, db: AsyncSession) -> None:
    wa_id = "919812345602"
    mobile = "9812345602"
    p1, _ = await _make_patient(db, mobile=mobile, full_name="Patient One")
    p2, _ = await _make_patient(db, mobile=mobile, full_name="Patient Two")

    body, headers = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "Hi"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    links = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.wa_id == wa_id))
    ).scalars().all()
    assert links == []

    outbound = (
        await db.execute(
            select(WhatsAppMessage).where(
                WhatsAppMessage.wa_id == wa_id, WhatsAppMessage.direction == "outbound"
            )
        )
    ).scalars().all()
    assert len(outbound) == 1
    assert outbound[0].message_type == "interactive"

    rows = outbound[0].raw_payload["interactive"]["action"]["sections"][0]["rows"]
    row_ids = {row["id"] for row in rows}
    assert f"wa_patient:{p1.id}" in row_ids
    assert f"wa_patient:{p2.id}" in row_ids


async def test_disambiguation_prompt_not_resent_within_ttl(client, db: AsyncSession) -> None:
    wa_id = "919812345603"
    mobile = "9812345603"
    await _make_patient(db, mobile=mobile, full_name="Patient A")
    await _make_patient(db, mobile=mobile, full_name="Patient B")

    body1, headers1 = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "Hi"))
    assert (await client.post("/api/whatsapp/webhook", content=body1, headers=headers1)).status_code == 200

    body2, headers2 = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "Hello again"))
    assert (await client.post("/api/whatsapp/webhook", content=body2, headers=headers2)).status_code == 200

    outbound = (
        await db.execute(
            select(WhatsAppMessage).where(
                WhatsAppMessage.wa_id == wa_id, WhatsAppMessage.direction == "outbound"
            )
        )
    ).scalars().all()
    # Exactly one disambiguation prompt (not resent within the TTL) — the
    # second turn falls through to Phase 4's Aria adapter instead, which
    # answers in plain text rather than leaving the patient with silence.
    prompts = [m for m in outbound if m.message_type == "interactive"]
    assert len(prompts) == 1


async def test_disambiguation_reply_creates_link(client, db: AsyncSession) -> None:
    wa_id = "919812345604"
    mobile = "9812345604"
    await _make_patient(db, mobile=mobile, full_name="Patient C")
    p2, _ = await _make_patient(db, mobile=mobile, full_name="Patient D")

    body, headers = _signed_body(
        _interactive_list_reply_payload(
            f"wamid.{uuid.uuid4().hex}", wa_id, f"wa_patient:{p2.id}", "Patient D"
        )
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    link = (await db.execute(select(WhatsAppLink).where(WhatsAppLink.wa_id == wa_id))).scalar_one()
    assert link.patient_id == p2.id
    assert link.link_method == WhatsAppLinkMethod.disambiguation_reply.value

    consent = (
        await db.execute(
            select(Consent).where(Consent.patient_id == p2.id, Consent.purpose == "whatsapp_optin")
        )
    ).scalar_one()
    assert consent.is_active is True

    # Unlike auto-link, an explicit disambiguation tap gets an explicit confirmation.
    confirmations = (
        await db.execute(
            select(WhatsAppMessage).where(
                WhatsAppMessage.wa_id == wa_id, WhatsAppMessage.direction == "outbound"
            )
        )
    ).scalars().all()
    assert len(confirmations) == 1
    assert "Patient D" in confirmations[0].body_text


async def test_disambiguation_reply_rejects_id_outside_roster(client, db: AsyncSession) -> None:
    """A forged/stale row id that isn't actually in this number's roster must never link."""
    wa_id = "919812345605"
    await _make_patient(db, mobile="9812345605", full_name="Patient E")
    foreign_patient_id = uuid.uuid4()

    body, headers = _signed_body(
        _interactive_list_reply_payload(
            f"wamid.{uuid.uuid4().hex}", wa_id, f"wa_patient:{foreign_patient_id}", "Someone Else"
        )
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    links = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.wa_id == wa_id))
    ).scalars().all()
    assert links == []


# ── Opt-out (STOP / बंद करें) ─────────────────────────────────────────────────


async def test_stop_keyword_withdraws_consent(client, db: AsyncSession) -> None:
    wa_id = "919812345606"
    patient, _ = await _make_patient(db, mobile="9812345606", full_name="Patient F")

    body1, headers1 = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "Hi"))
    assert (await client.post("/api/whatsapp/webhook", content=body1, headers=headers1)).status_code == 200
    assert await whatsapp_identity_service.is_opted_in(db, patient.id) is True

    body2, headers2 = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "STOP"))
    assert (await client.post("/api/whatsapp/webhook", content=body2, headers=headers2)).status_code == 200

    assert await whatsapp_identity_service.is_opted_in(db, patient.id) is False
    consent = (
        await db.execute(
            select(Consent).where(Consent.patient_id == patient.id, Consent.purpose == "whatsapp_optin")
        )
    ).scalar_one()
    assert consent.withdrawn_at is not None

    acks = (
        await db.execute(
            select(WhatsAppMessage).where(
                WhatsAppMessage.wa_id == wa_id,
                WhatsAppMessage.direction == "outbound",
                WhatsAppMessage.body_text == whatsapp_identity_service._OPTOUT_ACK_TEXT,
            )
        )
    ).scalars().all()
    # Phase 4's Aria adapter answers the earlier "Hi" too, but the STOP
    # keyword itself must always get exactly the one canned opt-out ack.
    assert len(acks) == 1
    # Must never promise a re-opt-in path that doesn't exist yet.
    assert "START" not in acks[0].body_text


async def test_stop_keyword_hindi_withdraws_consent(client, db: AsyncSession) -> None:
    wa_id = "919812345607"
    patient, _ = await _make_patient(db, mobile="9812345607", full_name="Patient G")

    body1, headers1 = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "Hi"))
    assert (await client.post("/api/whatsapp/webhook", content=body1, headers=headers1)).status_code == 200

    body2, headers2 = _signed_body(
        _inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "कृपया बंद करें")
    )
    assert (await client.post("/api/whatsapp/webhook", content=body2, headers=headers2)).status_code == 200

    assert await whatsapp_identity_service.is_opted_in(db, patient.id) is False


async def test_stop_from_unlinked_number_is_noop(client, db: AsyncSession) -> None:
    wa_id = "919812345608"
    body, headers = _signed_body(_inbound_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "stop"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = (
        await db.execute(
            select(WhatsAppMessage).where(
                WhatsAppMessage.wa_id == wa_id, WhatsAppMessage.direction == "outbound"
            )
        )
    ).scalars().all()
    assert outbound == []


# ── Pure unit tests (no HTTP layer) ──────────────────────────────────────────


async def test_linked_patient_none_when_no_link(db: AsyncSession) -> None:
    assert await whatsapp_identity_service.linked_patient(db, "919899000001") is None


async def test_linked_patient_returns_most_recent_link(db: AsyncSession) -> None:
    """A later disambiguation tap supersedes an earlier auto-link — the
    resolver must follow the newest link, not an arbitrary one."""
    from datetime import datetime, timedelta, timezone

    older = Patient(full_name="First Linked", ai_health_score=70, ai_score_delta=0)
    newer = Patient(full_name="Second Linked", ai_health_score=70, ai_score_delta=0)
    db.add_all([older, newer])
    await db.flush()

    wa_id = "919899000002"
    now = datetime.now(timezone.utc)
    db.add(WhatsAppLink(
        wa_id=wa_id, patient_id=older.id,
        link_method=WhatsAppLinkMethod.auto_verified_phone.value,
        created_at=now - timedelta(days=1),
    ))
    db.add(WhatsAppLink(
        wa_id=wa_id, patient_id=newer.id,
        link_method=WhatsAppLinkMethod.disambiguation_reply.value,
        created_at=now,
    ))
    await db.flush()

    resolved = await whatsapp_identity_service.linked_patient(db, wa_id)
    assert resolved is not None
    assert resolved.id == newer.id


def test_to_mobile_format_strips_91_prefix_for_12_digit_ids() -> None:
    assert whatsapp_identity_service.to_mobile_format("919812345678") == "9812345678"


def test_to_mobile_format_leaves_non_matching_formats_unchanged() -> None:
    assert whatsapp_identity_service.to_mobile_format("9812345678") == "9812345678"
    assert whatsapp_identity_service.to_mobile_format("123456789012") == "123456789012"


def test_is_stop_keyword_matches_english_and_hindi() -> None:
    assert whatsapp_identity_service._is_stop_keyword("stop") is True
    assert whatsapp_identity_service._is_stop_keyword("STOP") is True
    assert whatsapp_identity_service._is_stop_keyword("कृपया बंद करें") is True
    assert whatsapp_identity_service._is_stop_keyword("hello") is False
    assert whatsapp_identity_service._is_stop_keyword(None) is False


# ── Main account holder (general-conversation addressing) ───────────────────


async def test_main_account_holder_is_the_oldest_own_patient(
    db: AsyncSession,
) -> None:
    """General conversation must address the account holder even when the
    most recent link points at a dependent (e.g. after a family-member
    booking or a disambiguation tap picked the dependent)."""
    wa_id = "919812345690"
    holder, user = await _make_patient(db, mobile="9812345690", full_name="Shivani Kapoor")
    dependent, _ = await _make_patient(db, mobile="9812345690", full_name="Rohit Kapoor")
    # The dependent holds the most recent link — linked_patient follows it…
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=dependent.id, link_method="disambiguation_reply"))
    await db.flush()
    linked = await whatsapp_identity_service.linked_patient(db, wa_id)
    assert linked is not None and linked.id == dependent.id

    # …but the main-account-holder resolve returns the primary patient.
    main = await whatsapp_identity_service.main_account_holder(db, wa_id)
    assert main is not None
    assert main.id == holder.id


async def test_main_account_holder_falls_back_to_link_when_no_user_row(
    db: AsyncSession,
) -> None:
    """A linked patient whose number never registered a ``User`` (legacy
    link) still resolves through the link fallback."""
    wa_id = "919812345691"
    orphan = Patient(full_name="Linked Only", ai_health_score=70, ai_score_delta=0)
    db.add(orphan)
    await db.flush()
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=orphan.id, link_method="auto_verified_phone"))
    await db.flush()

    main = await whatsapp_identity_service.main_account_holder(db, wa_id)
    assert main is not None and main.id == orphan.id


async def test_main_account_holder_none_for_unknown_number(db: AsyncSession) -> None:
    assert await whatsapp_identity_service.main_account_holder(db, "919812345699") is None
