"""Tests for the WhatsApp Command Centre read API (Aria-on-WhatsApp Phase 7).

Two things matter most here and both are security properties, not features:

  - **Role gating.** These endpoints serve patient message content. Anything
    other than ``command_centre``/``admin`` must get a 403, including a
    perfectly valid patient token.
  - **PII minimisation.** The conversation *list* must never contain a full
    phone number — only the audited drill-down may — and both privileged reads
    must leave an ``audit_logs`` row naming the reader.

The rest covers the aggregations a wrong number would quietly corrupt:
containment rate, funnel conversion, and the unanswered-question queue.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.whatsapp_analytics import WhatsAppConversation
from app.models.whatsapp_message import WhatsAppMessage
from app.services import whatsapp_analytics_service as analytics


def _token(role: str = "command_centre") -> str:
    return jwt.encode(
        {"sub": str(uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )


def _cc() -> dict[str, str]:
    return {"Authorization": f"Bearer {_token('command_centre')}"}


def _wa_id() -> str:
    return f"9199{uuid.uuid4().int % 10**8:08d}"


async def _seed_conversation(
    db: AsyncSession, *, wa_id: str, inbound: str = "what are OPD timings"
) -> WhatsAppConversation:
    now = datetime.now(timezone.utc)
    db.add_all(
        [
            WhatsAppMessage(
                wa_id=wa_id, direction="inbound", message_type="text", status="received",
                body_text=inbound, meta_message_id=f"wamid.{uuid.uuid4().hex}",
                created_at=now - timedelta(minutes=10),
            ),
            WhatsAppMessage(
                wa_id=wa_id, direction="outbound", message_type="text", status="delivered",
                body_text="OPD runs 9am to 5pm.", meta_message_id=f"wamid.{uuid.uuid4().hex}",
                created_at=now - timedelta(minutes=9),
            ),
        ]
    )
    await db.flush()
    await analytics.process_pending(db, redis=None)
    return (
        await db.execute(
            select(WhatsAppConversation).where(WhatsAppConversation.wa_id == wa_id)
        )
    ).scalars().first()


async def _audit_actions(db: AsyncSession) -> list[str]:
    return list((await db.execute(select(AuditLog.action))).scalars().all())


# ── Role gating ──────────────────────────────────────────────────────────────


async def test_overview_requires_auth(client) -> None:
    assert (await client.get("/api/whatsapp/analytics/overview")).status_code == 401


async def test_patient_token_is_rejected(client) -> None:
    """A valid token for the wrong role must not read patient conversations."""
    r = await client.get(
        "/api/whatsapp/analytics/overview",
        headers={"Authorization": f"Bearer {_token('patient')}"},
    )
    assert r.status_code == 403


async def test_admin_token_is_accepted(client) -> None:
    r = await client.get(
        "/api/whatsapp/analytics/overview",
        headers={"Authorization": f"Bearer {_token('admin')}"},
    )
    assert r.status_code == 200


# ── Overview ─────────────────────────────────────────────────────────────────


async def test_overview_reports_real_numbers(client, db: AsyncSession) -> None:
    await _seed_conversation(db, wa_id=_wa_id())

    r = await client.get("/api/whatsapp/analytics/overview?window_days=7", headers=_cc())
    assert r.status_code == 200
    body = r.json()

    assert body["window_days"] == 7
    assert body["kpis"]["conversations"] >= 1
    assert body["kpis"]["messages"] >= 2
    # Zero-filled axes so a quiet day renders as a gap, not a missing point.
    assert len(body["volume_by_day"]) == 8
    assert len(body["peak_hours"]) == 24


async def test_overview_empty_window_does_not_divide_by_zero(client) -> None:
    r = await client.get("/api/whatsapp/analytics/overview?window_days=1", headers=_cc())
    assert r.status_code == 200
    kpis = r.json()["kpis"]
    assert kpis["conversations"] == 0
    assert kpis["containment_rate"] == 0.0
    assert kpis["avg_turns_per_conversation"] == 0.0


# ── Conversations list: PII minimisation ─────────────────────────────────────


async def test_conversation_list_never_exposes_full_number(
    client, db: AsyncSession
) -> None:
    wa_id = _wa_id()
    await _seed_conversation(db, wa_id=wa_id)

    r = await client.get("/api/whatsapp/analytics/conversations", headers=_cc())
    assert r.status_code == 200
    payload = r.text
    assert wa_id not in payload, "raw wa_id leaked into the conversation list"

    item = next(i for i in r.json()["items"] if i["wa_id_masked"].endswith(wa_id[-4:]))
    assert item["wa_id_masked"].startswith("••••")


async def test_conversation_list_filters_by_phone_suffix(
    client, db: AsyncSession
) -> None:
    """Staff search by the last digits they can actually see in the masked column."""
    wa_id = _wa_id()
    await _seed_conversation(db, wa_id=wa_id)

    r = await client.get(
        f"/api/whatsapp/analytics/conversations?phone={wa_id[-4:]}", headers=_cc()
    )
    assert r.status_code == 200
    assert r.json()["total"] >= 1

    miss = await client.get(
        "/api/whatsapp/analytics/conversations?phone=000000", headers=_cc()
    )
    assert miss.json()["total"] == 0


async def test_conversation_list_paginates(client, db: AsyncSession) -> None:
    for _ in range(3):
        await _seed_conversation(db, wa_id=_wa_id())

    r = await client.get(
        "/api/whatsapp/analytics/conversations?page=1&page_size=2", headers=_cc()
    )
    body = r.json()
    assert len(body["items"]) == 2
    assert body["total"] >= 3
    assert body["page_size"] == 2


# ── Drill-down: full number, audited ─────────────────────────────────────────


async def test_conversation_detail_returns_thread_and_audits(
    client, db: AsyncSession
) -> None:
    wa_id = _wa_id()
    conv = await _seed_conversation(db, wa_id=wa_id)

    r = await client.get(
        f"/api/whatsapp/analytics/conversations/{conv.id}", headers=_cc()
    )
    assert r.status_code == 200
    body = r.json()

    # This is the one endpoint permitted to return the raw number.
    assert body["wa_id"] == wa_id
    assert len(body["messages"]) == 2
    assert [m["direction"] for m in body["messages"]] == ["inbound", "outbound"]
    # Delivery state comes straight from the existing transport columns.
    assert body["messages"][1]["status"] == "delivered"

    assert "whatsapp.conversation.viewed" in await _audit_actions(db)


async def test_conversation_detail_audit_row_stores_only_masked_number(
    client, db: AsyncSession
) -> None:
    """The audit trail must not itself become a second store of the number."""
    wa_id = _wa_id()
    conv = await _seed_conversation(db, wa_id=wa_id)
    await client.get(f"/api/whatsapp/analytics/conversations/{conv.id}", headers=_cc())

    rows = (
        (
            await db.execute(
                select(AuditLog).where(AuditLog.action == "whatsapp.conversation.viewed")
            )
        )
        .scalars()
        .all()
    )
    assert rows
    for row in rows:
        assert wa_id not in str(row.metadata_)


async def test_unknown_conversation_is_404(client) -> None:
    r = await client.get(
        f"/api/whatsapp/analytics/conversations/{uuid.uuid4()}", headers=_cc()
    )
    assert r.status_code == 404


# ── Sentiment, intents, funnels, health ──────────────────────────────────────


async def test_sentiment_trends_returns_full_heatmap_grid(client) -> None:
    r = await client.get(
        "/api/whatsapp/analytics/sentiment/trends?window_days=7", headers=_cc()
    )
    assert r.status_code == 200
    # 7 weekdays × 24 hours, always dense so the grid never has holes.
    assert len(r.json()["heatmap"]) == 7 * 24


async def test_intent_insights_surfaces_unanswered_questions(
    client, db: AsyncSession
) -> None:
    # A conversation where the bot admits it cannot answer → knowledge gap.
    wa_id = _wa_id()
    now = datetime.now(timezone.utc)
    db.add_all(
        [
            WhatsAppMessage(
                wa_id=wa_id, direction="inbound", message_type="text", status="received",
                body_text="do you do robotic knee replacement surgery",
                meta_message_id=f"wamid.{uuid.uuid4().hex}",
                created_at=now - timedelta(minutes=5),
            ),
            WhatsAppMessage(
                wa_id=wa_id, direction="outbound", message_type="text", status="sent",
                body_text="I don't have that information. Please contact the front desk.",
                meta_message_id=f"wamid.{uuid.uuid4().hex}",
                created_at=now - timedelta(minutes=4),
            ),
        ]
    )
    await db.flush()
    await analytics.process_pending(db, redis=None)

    r = await client.get("/api/whatsapp/analytics/intents?window_days=7", headers=_cc())
    assert r.status_code == 200
    questions = [u["question"] for u in r.json()["unanswered"]]
    assert any("robotic knee" in q for q in questions)


async def test_funnels_report_entry_cohort(client, db: AsyncSession) -> None:
    await _seed_conversation(db, wa_id=_wa_id())

    r = await client.get("/api/whatsapp/analytics/funnels?window_days=7", headers=_cc())
    assert r.status_code == 200
    steps = r.json()["booking_funnel"]
    assert steps[0]["event_type"] == "conversation_started"
    assert steps[0]["count"] >= 1
    # The entry step is by definition 100% of its own cohort.
    assert steps[0]["conversion"] == 100.0


async def test_bot_health_reports_template_performance(client, db: AsyncSession) -> None:
    now = datetime.now(timezone.utc)
    db.add_all(
        [
            WhatsAppMessage(
                wa_id=_wa_id(), direction="outbound", message_type="template",
                status="read", template_name="noshow_check_v1",
                meta_message_id=f"wamid.{uuid.uuid4().hex}", created_at=now,
            ),
            WhatsAppMessage(
                wa_id=_wa_id(), direction="outbound", message_type="template",
                status="failed", template_name="noshow_check_v1",
                meta_message_id=f"wamid.{uuid.uuid4().hex}", created_at=now,
            ),
        ]
    )
    await db.flush()

    r = await client.get("/api/whatsapp/analytics/health?window_days=7", headers=_cc())
    assert r.status_code == 200
    body = r.json()
    template = next(t for t in body["templates"] if t["template_name"] == "noshow_check_v1")
    assert template["sent"] == 2
    assert template["read"] == 1
    assert template["failed"] == 1
    assert template["delivery_rate"] == 50.0


# ── Export ───────────────────────────────────────────────────────────────────


async def test_export_is_csv_metadata_only_and_audited(
    client, db: AsyncSession
) -> None:
    wa_id = _wa_id()
    await _seed_conversation(db, wa_id=wa_id, inbound="secret medical detail")

    r = await client.get(
        "/api/whatsapp/analytics/conversations/export?window_days=7", headers=_cc()
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")

    body = r.text
    # A spreadsheet outlives every retention policy, so it carries no message
    # bodies and no full numbers.
    assert "secret medical detail" not in body
    assert wa_id not in body
    assert "conversation_id,contact_masked" in body

    assert "whatsapp.analytics.exported" in await _audit_actions(db)
