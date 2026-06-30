"""Tests for the Aria-on-WhatsApp sweep-driven outbound reminders (Phase 5).

Covers the billing / refill / pharmacy-ready sweep: eligibility windows,
exclusions, the recency backfill guards (billing due_date + pharmacy
ready_at), per-entity idempotency via the dispatch ledger, the opt-out skip
(row recorded, no send), and the privacy contract (no drug names in the
refill/pharmacy bodies; only a balance + deep link in billing).

Graph API sends are monkeypatched at ``whatsapp_service._post_to_graph`` and
the posted payload captured, the same strategy the other WhatsApp suites use.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as cfg_settings
from app.models.consent import Consent
from app.models.invoice import Invoice, InvoiceStatus
from app.models.medication import Medication, MedicationStatus
from app.models.patient import Patient
from app.models.prescription import (
    FulfillmentStatus,
    Prescription,
    PrescriptionFulfillment,
    PrescriptionStatus,
)
from app.models.user import User, UserRole
from app.models.whatsapp_link import WhatsAppLink
from app.models.whatsapp_message import (
    WhatsAppDirection,
    WhatsAppMessage,
    WhatsAppMessageType,
)
from app.models.whatsapp_outbound_dispatch import WhatsAppOutboundDispatch
from app.services import whatsapp_outbound_sweep_service as sweep
from app.services import whatsapp_service

_PORTAL_BASE = "https://patient.test"


@pytest.fixture(autouse=True)
def _portal_base(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        cfg_settings, "WHATSAPP_PATIENT_PORTAL_BASE_URL", _PORTAL_BASE, raising=False
    )


@pytest.fixture
def sent_payloads(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    payloads: list[dict] = []

    async def _fake_post_to_graph(payload: dict) -> dict:
        payloads.append(payload)
        return {"messages": [{"id": f"wamid.mock.{uuid.uuid4().hex}"}]}

    monkeypatch.setattr(whatsapp_service, "_post_to_graph", _fake_post_to_graph)
    return payloads


async def _make_patient(
    db: AsyncSession, *, full_name: str, wa_id: str, opted_out: bool = False
) -> Patient:
    user = User(mobile=wa_id[-10:], role=UserRole.patient, is_active=True)
    db.add(user)
    await db.flush()
    patient = Patient(
        user_id=user.id, full_name=full_name, ai_health_score=70, ai_score_delta=0
    )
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


async def _make_invoice(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    status: InvoiceStatus = InvoiceStatus.unpaid,
    total: int = 150000,
    amount_paid: int = 0,
    due_offset_days: int = -1,
) -> Invoice:
    today = date.today()
    inv = Invoice(
        patient_id=patient_id,
        status=status,
        total=total,
        amount_paid=amount_paid,
        invoice_date=today - timedelta(days=10),
        due_date=today + timedelta(days=due_offset_days),
    )
    db.add(inv)
    await db.flush()
    return inv


async def _make_medication(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    status: MedicationStatus = MedicationStatus.active,
    refill_due: bool = True,
) -> Medication:
    med = Medication(
        patient_id=patient_id,
        name="Drug X",
        dose="10mg",
        frequency="OD",
        status=status,
        refill_due=refill_due,
        prescribed_at=date.today() - timedelta(days=20),
    )
    db.add(med)
    await db.flush()
    return med


async def _make_ready_fulfillment(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    doctor_id: uuid.UUID,
    status: FulfillmentStatus = FulfillmentStatus.ready,
    ready_offset: timedelta = timedelta(minutes=5),
) -> PrescriptionFulfillment:
    rx = Prescription(
        patient_id=patient_id,
        doctor_id=doctor_id,
        status=PrescriptionStatus.active,
        prescribed_at=date.today(),
    )
    db.add(rx)
    await db.flush()
    ff = PrescriptionFulfillment(
        prescription_id=rx.id,
        status=status,
        ready_at=datetime.now(timezone.utc) - ready_offset,
    )
    db.add(ff)
    await db.flush()
    return ff


async def _templates(db: AsyncSession, name: str) -> list[WhatsAppMessage]:
    return list(
        (
            await db.execute(
                select(WhatsAppMessage).where(
                    WhatsAppMessage.direction == WhatsAppDirection.outbound.value,
                    WhatsAppMessage.message_type == WhatsAppMessageType.template.value,
                    WhatsAppMessage.template_name == name,
                )
            )
        ).scalars().all()
    )


# ── Billing ──────────────────────────────────────────────────────────────────


async def test_billing_sends_for_past_due_invoice(db, sent_payloads) -> None:
    patient = await _make_patient(db, full_name="Bill One", wa_id="919810000001")
    await _make_invoice(db, patient_id=patient.id, total=150000, amount_paid=50000)

    count = await sweep._sweep_billing(db)
    assert count == 1

    msgs = await _templates(db, "billing_reminder_v1")
    assert len(msgs) == 1
    params = [p["text"] for p in sent_payloads[0]["template"]["components"][0]["parameters"]]
    assert params[0] == "1,000.00"  # (150000 - 50000) paise → ₹1,000.00 balance
    assert params[-1] == f"{_PORTAL_BASE}/portal/billing"

    dispatch = (await db.execute(select(WhatsAppOutboundDispatch))).scalars().all()
    assert len(dispatch) == 1
    assert dispatch[0].status == "sent"


async def test_billing_skips_paid_invoice(db, sent_payloads) -> None:
    patient = await _make_patient(db, full_name="Bill Paid", wa_id="919810000002")
    await _make_invoice(db, patient_id=patient.id, status=InvoiceStatus.paid, amount_paid=150000)
    assert await sweep._sweep_billing(db) == 0


async def test_billing_skips_not_yet_due(db, sent_payloads) -> None:
    patient = await _make_patient(db, full_name="Bill Future", wa_id="919810000003")
    await _make_invoice(db, patient_id=patient.id, due_offset_days=3)
    assert await sweep._sweep_billing(db) == 0


async def test_billing_skips_outside_lookback(db, sent_payloads) -> None:
    patient = await _make_patient(db, full_name="Bill Old", wa_id="919810000004")
    await _make_invoice(db, patient_id=patient.id, due_offset_days=-40)  # lookback is 14d
    assert await sweep._sweep_billing(db) == 0


async def test_billing_is_idempotent(db, sent_payloads) -> None:
    patient = await _make_patient(db, full_name="Bill Idem", wa_id="919810000005")
    await _make_invoice(db, patient_id=patient.id)
    assert await sweep._sweep_billing(db) == 1
    assert await sweep._sweep_billing(db) == 0
    assert len((await db.execute(select(WhatsAppOutboundDispatch))).scalars().all()) == 1


async def test_billing_opted_out_records_skip_no_send(db, sent_payloads) -> None:
    patient = await _make_patient(db, full_name="Bill Out", wa_id="919810000006", opted_out=True)
    await _make_invoice(db, patient_id=patient.id)

    assert await sweep._sweep_billing(db) == 0  # no WhatsApp send counted
    assert sent_payloads == []
    dispatch = (await db.execute(select(WhatsAppOutboundDispatch))).scalars().one()
    assert dispatch.status == "skipped"  # but recorded, so never re-scanned


# ── Refill ───────────────────────────────────────────────────────────────────


async def test_refill_sends_for_active_due_medication(db, sent_payloads) -> None:
    patient = await _make_patient(db, full_name="Refill One", wa_id="919820000001")
    await _make_medication(db, patient_id=patient.id, refill_due=True)

    assert await sweep._sweep_refill(db) == 1
    msgs = await _templates(db, "refill_reminder_v1")
    assert len(msgs) == 1
    payload = sent_payloads[0]
    assert payload["template"]["components"][0]["parameters"][0]["text"] == (
        f"{_PORTAL_BASE}/portal/medications"
    )
    assert "Drug X" not in json.dumps(payload)  # drug name never in the body


async def test_refill_skips_not_due(db, sent_payloads) -> None:
    patient = await _make_patient(db, full_name="Refill NotDue", wa_id="919820000002")
    await _make_medication(db, patient_id=patient.id, refill_due=False)
    assert await sweep._sweep_refill(db) == 0


async def test_refill_skips_stopped_medication(db, sent_payloads) -> None:
    patient = await _make_patient(db, full_name="Refill Stopped", wa_id="919820000003")
    await _make_medication(
        db, patient_id=patient.id, status=MedicationStatus.stopped, refill_due=True
    )
    assert await sweep._sweep_refill(db) == 0


# ── Pharmacy-ready ───────────────────────────────────────────────────────────


async def test_pharmacy_sends_for_ready_fulfillment(db, sent_payloads, doctor) -> None:
    patient = await _make_patient(db, full_name="Pharm One", wa_id="919830000001")
    await _make_ready_fulfillment(db, patient_id=patient.id, doctor_id=doctor.id)

    assert await sweep._sweep_pharmacy(db) == 1
    msgs = await _templates(db, "pharmacy_ready_v1")
    assert len(msgs) == 1
    assert sent_payloads[0]["template"]["components"][0]["parameters"][0]["text"] == (
        f"{_PORTAL_BASE}/portal/prescriptions"
    )


async def test_pharmacy_skips_collected(db, sent_payloads, doctor) -> None:
    patient = await _make_patient(db, full_name="Pharm Collected", wa_id="919830000002")
    await _make_ready_fulfillment(
        db, patient_id=patient.id, doctor_id=doctor.id, status=FulfillmentStatus.collected
    )
    assert await sweep._sweep_pharmacy(db) == 0


async def test_pharmacy_skips_old_ready(db, sent_payloads, doctor) -> None:
    patient = await _make_patient(db, full_name="Pharm Old", wa_id="919830000003")
    await _make_ready_fulfillment(
        db, patient_id=patient.id, doctor_id=doctor.id, ready_offset=timedelta(days=2)
    )  # lookback is 24h
    assert await sweep._sweep_pharmacy(db) == 0


# ── Combined ─────────────────────────────────────────────────────────────────


async def test_run_outbound_sweep_returns_all_counts(db, sent_payloads, doctor) -> None:
    p1 = await _make_patient(db, full_name="All Bill", wa_id="919840000001")
    p2 = await _make_patient(db, full_name="All Refill", wa_id="919840000002")
    p3 = await _make_patient(db, full_name="All Pharm", wa_id="919840000003")
    await _make_invoice(db, patient_id=p1.id)
    await _make_medication(db, patient_id=p2.id)
    await _make_ready_fulfillment(db, patient_id=p3.id, doctor_id=doctor.id)

    counts = await sweep.run_outbound_sweep(db)
    assert counts == {"billing": 1, "refill": 1, "pharmacy": 1}
