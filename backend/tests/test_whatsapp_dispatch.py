"""Tests for the Aria-on-WhatsApp background dispatcher (Phase 6).

Covers enqueue (registry-gated, patient-resolved, DB-only) and the worker:
a pending row is sent, an opted-out patient is skipped, a transient Meta
failure is retried with backoff, and retries exhaust to ``dead``. A row whose
``next_attempt_at`` is in the future is not picked up early.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as cfg_settings
from app.models.consent import Consent
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.models.whatsapp_link import WhatsAppLink
from app.models.whatsapp_message import (
    WhatsAppDirection,
    WhatsAppMessage,
    WhatsAppMessageType,
)
from app.models.whatsapp_outbound_queue import WhatsAppOutboundQueue
from app.services import whatsapp_dispatch_service as dispatch
from app.services import whatsapp_service

_PORTAL_BASE = "https://patient.test"


@pytest.fixture(autouse=True)
def _portal_base(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        cfg_settings, "WHATSAPP_PATIENT_PORTAL_BASE_URL", _PORTAL_BASE, raising=False
    )


@pytest.fixture
def ok_send(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    payloads: list[dict] = []

    async def _fake(payload: dict) -> dict:
        payloads.append(payload)
        return {"messages": [{"id": f"wamid.mock.{uuid.uuid4().hex}"}]}

    monkeypatch.setattr(whatsapp_service, "_post_to_graph", _fake)
    return payloads


@pytest.fixture
def failing_send(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _fake(payload: dict) -> dict:
        raise RuntimeError("meta unavailable")

    monkeypatch.setattr(whatsapp_service, "_post_to_graph", _fake)


async def _make_patient(
    db: AsyncSession, *, wa_id: str, opted_out: bool = False
) -> Patient:
    user = User(mobile=wa_id[-10:], role=UserRole.patient, is_active=True)
    db.add(user)
    await db.flush()
    patient = Patient(user_id=user.id, full_name="Q", ai_health_score=70, ai_score_delta=0)
    db.add(patient)
    await db.flush()
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=patient.id, link_method="auto_verified_phone"))
    if opted_out:
        db.add(
            Consent(
                patient_id=patient.id,
                purpose="whatsapp_optin",
                version="1.0",
                granted_at=datetime.now(timezone.utc),
                withdrawn_at=datetime.now(timezone.utc),
                is_active=False,
            )
        )
    await db.flush()
    return patient


async def _queue_rows(db: AsyncSession) -> list[WhatsAppOutboundQueue]:
    return list((await db.execute(select(WhatsAppOutboundQueue))).scalars().all())


# ── enqueue ──────────────────────────────────────────────────────────────────


async def test_enqueue_creates_pending_row(db: AsyncSession) -> None:
    patient = await _make_patient(db, wa_id="919860000001")
    row = await dispatch.enqueue_for_event(
        db,
        user_id=patient.user_id,
        event_type="lab_report_released",
        action_url="/portal/lab-reports/x",
        metadata={"lab_report_id": "x"},
    )
    assert row is not None
    assert row.status == "pending"
    assert row.event_type == "lab_report_released"
    assert row.patient_id == patient.id


async def test_enqueue_skips_non_registry_event(db: AsyncSession) -> None:
    patient = await _make_patient(db, wa_id="919860000002")
    row = await dispatch.enqueue_for_event(
        db, user_id=patient.user_id, event_type="critical_lab_value"
    )
    assert row is None
    assert await _queue_rows(db) == []


async def test_enqueue_noop_when_not_a_patient(db: AsyncSession) -> None:
    row = await dispatch.enqueue_for_event(
        db, user_id=uuid.uuid4(), event_type="lab_report_released"
    )
    assert row is None
    assert await _queue_rows(db) == []


# ── worker ───────────────────────────────────────────────────────────────────


async def test_process_sends_pending_row(db: AsyncSession, ok_send: list[dict]) -> None:
    patient = await _make_patient(db, wa_id="919860000010")
    await dispatch.enqueue_for_event(
        db,
        user_id=patient.user_id,
        event_type="lab_report_released",
        action_url="/portal/lab-reports/x",
    )

    counts = await dispatch.process_queue(db)
    assert counts["sent"] == 1
    assert (await _queue_rows(db))[0].status == "sent"
    templates = (
        await db.execute(
            select(WhatsAppMessage).where(
                WhatsAppMessage.direction == WhatsAppDirection.outbound.value,
                WhatsAppMessage.message_type == WhatsAppMessageType.template.value,
            )
        )
    ).scalars().all()
    assert len(templates) == 1
    assert ok_send  # a Graph call was made


async def test_process_skips_opted_out(db: AsyncSession, ok_send: list[dict]) -> None:
    patient = await _make_patient(db, wa_id="919860000011", opted_out=True)
    await dispatch.enqueue_for_event(
        db, user_id=patient.user_id, event_type="lab_report_released"
    )

    counts = await dispatch.process_queue(db)
    assert counts["skipped"] == 1
    assert counts["sent"] == 0
    assert (await _queue_rows(db))[0].status == "skipped"
    assert ok_send == []  # opt-out gate hit before any Graph call


async def test_process_transient_failure_retries_with_backoff(
    db: AsyncSession, failing_send: None
) -> None:
    patient = await _make_patient(db, wa_id="919860000012")
    await dispatch.enqueue_for_event(
        db, user_id=patient.user_id, event_type="lab_report_released"
    )

    counts = await dispatch.process_queue(db)
    assert counts["retried"] == 1
    assert counts["sent"] == 0

    row = (await _queue_rows(db))[0]
    assert row.status == "pending"  # still queued for another try
    assert row.attempts == 1
    assert row.last_error is not None
    # Backed off: next attempt pushed past enqueue time (both DB-sourced, so the
    # comparison is tz-representation-agnostic across SQLite/Postgres).
    assert row.next_attempt_at > row.created_at


async def test_process_marks_dead_after_max_attempts(
    db: AsyncSession, failing_send: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cfg_settings, "WHATSAPP_DISPATCH_MAX_ATTEMPTS", 1, raising=False)
    patient = await _make_patient(db, wa_id="919860000013")
    await dispatch.enqueue_for_event(
        db, user_id=patient.user_id, event_type="lab_report_released"
    )

    counts = await dispatch.process_queue(db)
    assert counts["dead"] == 1
    row = (await _queue_rows(db))[0]
    assert row.status == "dead"
    assert row.attempts == 1


async def test_process_respects_future_next_attempt_at(
    db: AsyncSession, ok_send: list[dict]
) -> None:
    patient = await _make_patient(db, wa_id="919860000014")
    db.add(
        WhatsAppOutboundQueue(
            patient_id=patient.id,
            event_type="lab_report_released",
            action_url="/portal/lab-reports/x",
            payload={},
            status="pending",
            attempts=0,
            next_attempt_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
    )
    await db.flush()

    counts = await dispatch.process_queue(db)
    assert counts == {"sent": 0, "skipped": 0, "retried": 0, "dead": 0}
    assert (await _queue_rows(db))[0].status == "pending"  # untouched, not yet due
    assert ok_send == []
