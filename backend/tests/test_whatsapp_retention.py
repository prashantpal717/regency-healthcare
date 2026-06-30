"""Tests for Aria-on-WhatsApp DPDP retention + erasure (Phase 6 — compliance).

Covers the daily retention purge (expired message logs deleted, recent kept,
purge audited) and the patient erasure primitive (links / no-show checks /
outbound ledger / opt-in consent removed, message log removed only for numbers
no longer linked to anyone, erasure audited). The audit assertions double as
the Phase-6 "every WhatsApp state change writes to audit_logs" acceptance check
for these two operations.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.audit_log import AuditLog
from app.models.consent import Consent
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.models.whatsapp_link import WhatsAppLink
from app.models.whatsapp_message import WhatsAppMessage
from app.models.whatsapp_noshow_check import WhatsAppNoShowCheck, WhatsAppNoShowStatus
from app.models.whatsapp_outbound_dispatch import WhatsAppOutboundDispatch
from app.services import whatsapp_retention_service as retention


async def _make_message(db: AsyncSession, *, wa_id: str, age_days: int) -> WhatsAppMessage:
    msg = WhatsAppMessage(
        wa_id=wa_id,
        direction="inbound",
        message_type="text",
        status="received",
        body_text="hello",
        created_at=datetime.now(timezone.utc) - timedelta(days=age_days),
    )
    db.add(msg)
    await db.flush()
    return msg


async def _make_patient(db: AsyncSession, *, full_name: str, wa_id: str) -> Patient:
    # Unique mobile per user (a shared wa_id can map to several patients/users,
    # but User.mobile is unique) — the link, not the mobile, ties them to wa_id.
    mobile = f"9{uuid.uuid4().int % 10**9:09d}"
    user = User(mobile=mobile, role=UserRole.patient, is_active=True)
    db.add(user)
    await db.flush()
    patient = Patient(
        user_id=user.id, full_name=full_name, ai_health_score=70, ai_score_delta=0
    )
    db.add(patient)
    await db.flush()
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=patient.id, link_method="auto_verified_phone"))
    await db.flush()
    return patient


async def _audit_actions(db: AsyncSession) -> list[str]:
    return list((await db.execute(select(AuditLog.action))).scalars().all())


# ── Retention purge ──────────────────────────────────────────────────────────


async def test_purge_deletes_expired_keeps_recent(db: AsyncSession) -> None:
    await _make_message(db, wa_id="919900000001", age_days=200)  # past 90d horizon
    await _make_message(db, wa_id="919900000001", age_days=1)    # well within horizon

    count = await retention.purge_expired_messages(db)
    assert count == 1

    remaining = (await db.execute(select(WhatsAppMessage))).scalars().all()
    assert len(remaining) == 1

    actions = await _audit_actions(db)
    assert "whatsapp.retention.purged" in actions


async def test_purge_noop_when_nothing_expired(db: AsyncSession) -> None:
    await _make_message(db, wa_id="919900000002", age_days=1)
    assert await retention.purge_expired_messages(db) == 0
    assert "whatsapp.retention.purged" not in await _audit_actions(db)


# ── Patient erasure ──────────────────────────────────────────────────────────


async def test_erase_removes_patient_whatsapp_footprint(
    db: AsyncSession, doctor, hospital
) -> None:
    wa_id = "919900000010"
    patient = await _make_patient(db, full_name="Erase Me", wa_id=wa_id)

    db.add(
        Consent(
            patient_id=patient.id,
            purpose="whatsapp_optin",
            version="1.0",
            granted_at=datetime.now(timezone.utc),
            is_active=True,
        )
    )
    appt = Appointment(
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        type=AppointmentType.opd,
        status=AppointmentStatus.confirmed,
        appointment_date=date.today(),
        appointment_time=time(10, 0),
    )
    db.add(appt)
    await db.flush()
    db.add(
        WhatsAppNoShowCheck(
            appointment_id=appt.id,
            patient_id=patient.id,
            wa_id=wa_id,
            status=WhatsAppNoShowStatus.sent,
            sent_at=datetime.now(timezone.utc),
        )
    )
    db.add(
        WhatsAppOutboundDispatch(
            use_case="billing_reminder",
            entity_id=uuid.uuid4(),
            patient_id=patient.id,
            status="sent",
            wa_id=wa_id,
        )
    )
    await _make_message(db, wa_id=wa_id, age_days=1)
    await db.flush()

    counts = await retention.erase_patient_whatsapp_data(db, patient.id)

    assert counts["links"] == 1
    assert counts["messages"] == 1
    assert counts["noshow_checks"] == 1
    assert counts["dispatches"] == 1
    assert counts["consents"] == 1

    link_q = select(WhatsAppLink).where(WhatsAppLink.patient_id == patient.id)
    assert (await db.execute(link_q)).first() is None
    msg_q = select(WhatsAppMessage).where(WhatsAppMessage.wa_id == wa_id)
    assert (await db.execute(msg_q)).first() is None
    disp_q = select(WhatsAppOutboundDispatch).where(
        WhatsAppOutboundDispatch.patient_id == patient.id
    )
    assert (await db.execute(disp_q)).first() is None
    consent_q = select(Consent).where(
        Consent.patient_id == patient.id, Consent.purpose == "whatsapp_optin"
    )
    assert (await db.execute(consent_q)).first() is None
    assert "whatsapp.erasure" in await _audit_actions(db)


async def test_erase_shared_number_keeps_other_patients_messages(db: AsyncSession) -> None:
    """A family number: erasing one patient must not delete the channel log
    while another patient is still linked to that same wa_id."""
    wa_id = "919900000020"
    patient_a = await _make_patient(db, full_name="Patient A", wa_id=wa_id)
    patient_b = await _make_patient(db, full_name="Patient B", wa_id=wa_id)
    await _make_message(db, wa_id=wa_id, age_days=1)

    counts = await retention.erase_patient_whatsapp_data(db, patient_a.id)

    assert counts["links"] == 1
    assert counts["messages"] == 0  # wa_id still linked to patient B → log kept
    msg_q = select(WhatsAppMessage).where(WhatsAppMessage.wa_id == wa_id)
    assert (await db.execute(msg_q)).first() is not None
    # Patient A's link gone; Patient B's link remains.
    remaining = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.wa_id == wa_id))
    ).scalars().all()
    assert len(remaining) == 1
    assert remaining[0].patient_id == patient_b.id
