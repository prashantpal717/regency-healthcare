"""Tests for the Aria-on-WhatsApp no-show prevention engine (Phase 3).

Covers the rule-based reply classifier (the plan's named top risk), the
T-2h send / T-30m nudge / T-15m escalate sweep (eligibility windows,
exclusion rules, idempotency, the escalate-before-nudge ordering for an
overdue tick, and the "never silent auto-cancel" front-desk hand-off), and
inbound reply resolution via the webhook (button vs. free-text, ambiguous
replies, multi-check ambiguity, and post-escalation resolution).

Outbound sends are exercised end-to-end except for the actual Graph API
call, monkeypatched at ``whatsapp_service._post_to_graph`` — the same
network-avoidance strategy used by ``test_whatsapp.py`` /
``test_whatsapp_identity.py``, with no new mocking dependency.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import settings as dep_settings
from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.consent import Consent
from app.models.notification import Notification, NotificationEventType
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.models.whatsapp_link import WhatsAppLink
from app.models.whatsapp_noshow_check import WhatsAppNoShowCheck, WhatsAppNoShowStatus
from app.services import whatsapp_noshow_service, whatsapp_service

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


def _inbound_text_payload(message_id: str, wa_id: str, text: str) -> dict:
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


def _inbound_button_payload(message_id: str, wa_id: str, button_text: str) -> dict:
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
                                    "type": "button",
                                    "button": {"text": button_text},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


async def _make_patient(
    db: AsyncSession, *, mobile: str | None, full_name: str
) -> tuple[Patient, User | None]:
    """Create a ``Patient``, optionally backed by a ``User`` with ``mobile``.

    ``mobile=None`` builds a caregiver-dependent shape: no ``User`` row, so
    the patient has no contactable number of their own (only an explicit
    ``WhatsAppLink`` could reach them).
    """
    user = None
    if mobile is not None:
        user = User(mobile=mobile, role=UserRole.patient, is_active=True)
        db.add(user)
        await db.flush()

    patient = Patient(
        user_id=user.id if user is not None else None,
        full_name=full_name,
        ai_health_score=75,
        ai_score_delta=0,
    )
    db.add(patient)
    await db.flush()
    return patient, user


async def _make_appointment(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    doctor_id: uuid.UUID,
    hospital_id: uuid.UUID,
    scheduled_at: datetime,
    appt_type: AppointmentType = AppointmentType.opd,
    appt_status: AppointmentStatus = AppointmentStatus.waiting,
    is_walk_in: bool = False,
) -> Appointment:
    """A no-show-candidate appointment. ``slot_id``/``session_id`` stay ``None``.

    The DB CHECK enforcing their mutual exclusivity is created via a raw
    Alembic operation, not declared on the ORM model, so it does not exist
    in the ``Base.metadata.create_all()``-built test schema — safe here.
    """
    appt = Appointment(
        patient_id=patient_id,
        doctor_id=doctor_id,
        hospital_id=hospital_id,
        type=appt_type,
        status=appt_status,
        appointment_date=scheduled_at.date(),
        appointment_time=scheduled_at.time(),
        estimated_visit_time=scheduled_at if appt_type == AppointmentType.opd else None,
        is_walk_in=is_walk_in,
    )
    db.add(appt)
    await db.flush()
    return appt


async def _seed_pending_check(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    doctor_id: uuid.UUID,
    hospital_id: uuid.UUID,
    wa_id: str,
    status: WhatsAppNoShowStatus,
) -> tuple[Appointment, WhatsAppNoShowCheck]:
    now = datetime.now(timezone.utc)
    appt = await _make_appointment(
        db,
        patient_id=patient_id,
        doctor_id=doctor_id,
        hospital_id=hospital_id,
        scheduled_at=now + timedelta(hours=1),
    )
    check = WhatsAppNoShowCheck(
        appointment_id=appt.id,
        patient_id=patient_id,
        wa_id=wa_id,
        status=status,
        sent_at=now,
    )
    db.add(check)
    await db.flush()
    return appt, check


# ── Rule-based reply classifier (unit) ──────────────────────────────────────


def test_classify_reply_button_text_confirm() -> None:
    assert whatsapp_noshow_service.classify_reply("Yes / हाँ") == "confirm"


def test_classify_reply_confirm_phrases() -> None:
    for phrase in ["yes", "Yes", "ok", "okay", "confirm", "confirmed", "haan", "haanji"]:
        assert whatsapp_noshow_service.classify_reply(phrase) == "confirm"


def test_classify_reply_button_text_decline() -> None:
    assert whatsapp_noshow_service.classify_reply("No / नहीं") == "decline"


def test_classify_reply_decline_phrases() -> None:
    for phrase in ["no", "n", "cancel", "not coming", "nahi", "nahin", "cancel kar do"]:
        assert whatsapp_noshow_service.classify_reply(phrase) == "decline"


def test_classify_reply_adversarial_qualified_yes_is_ambiguous() -> None:
    """The plan's own adversarial example: a qualified "yes" must never confirm."""
    assert whatsapp_noshow_service.classify_reply("haan thoda late ho jaunga") == "ambiguous"


def test_classify_reply_empty_or_none_is_ambiguous() -> None:
    assert whatsapp_noshow_service.classify_reply(None) == "ambiguous"
    assert whatsapp_noshow_service.classify_reply("") == "ambiguous"


def test_to_wa_id_prepends_country_code_for_10_digit_mobile() -> None:
    assert whatsapp_noshow_service._to_wa_id("9812345678") == "919812345678"


def test_to_wa_id_passes_through_non_10_digit_unchanged() -> None:
    assert whatsapp_noshow_service._to_wa_id("919812345678") == "919812345678"


# ── run_reminder_sweep: send eligibility + exclusions ───────────────────────


async def test_sweep_sends_for_opd_waiting_appointment_with_link(db, doctor, hospital) -> None:
    patient, _ = await _make_patient(db, mobile="9812340001", full_name="Patient One")
    wa_id = "919812340001"
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=patient.id, link_method="auto_verified_phone"))
    appt = await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    await db.flush()

    counts = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts == {"sent": 1, "nudged": 0, "escalated": 0}

    check = (
        await db.execute(
            select(WhatsAppNoShowCheck).where(WhatsAppNoShowCheck.appointment_id == appt.id)
        )
    ).scalar_one()
    assert check.status == WhatsAppNoShowStatus.sent
    assert check.wa_id == wa_id


async def test_sweep_sends_for_teleconsult_via_user_mobile_fallback(db, doctor, hospital) -> None:
    """No ``WhatsAppLink`` on file — falls back to deriving ``wa_id`` from ``User.mobile``."""
    patient, _ = await _make_patient(db, mobile="9812340002", full_name="Patient Two")
    appt = await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1),
        appt_type=AppointmentType.teleconsult,
        appt_status=AppointmentStatus.confirmed,
    )
    await db.flush()

    counts = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts["sent"] == 1

    check = (
        await db.execute(
            select(WhatsAppNoShowCheck).where(WhatsAppNoShowCheck.appointment_id == appt.id)
        )
    ).scalar_one()
    assert check.wa_id == "919812340002"


async def test_sweep_does_not_send_outside_lead_window(db, doctor, hospital) -> None:
    patient, _ = await _make_patient(db, mobile="9812340003", full_name="Patient Three")
    await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=datetime.now(timezone.utc) + timedelta(hours=5),
    )
    await db.flush()

    counts = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts["sent"] == 0


async def test_sweep_excludes_emergency_type(db, doctor, hospital) -> None:
    patient, _ = await _make_patient(db, mobile="9812340004", full_name="Patient Four")
    await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1),
        appt_type=AppointmentType.emergency,
        appt_status=AppointmentStatus.confirmed,
    )
    await db.flush()

    counts = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts["sent"] == 0


async def test_sweep_excludes_walk_in(db, doctor, hospital) -> None:
    patient, _ = await _make_patient(db, mobile="9812340005", full_name="Patient Five")
    await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1),
        is_walk_in=True,
    )
    await db.flush()

    counts = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts["sent"] == 0


async def test_sweep_skips_patient_with_no_contactable_number(db, doctor, hospital) -> None:
    """Caregiver dependent: no ``User``, no ``WhatsAppLink`` — nothing to send to."""
    patient, _ = await _make_patient(db, mobile=None, full_name="Dependent Child")
    await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    await db.flush()

    counts = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts["sent"] == 0
    assert (await db.execute(select(WhatsAppNoShowCheck))).scalars().all() == []


async def test_sweep_skips_patient_who_opted_out(db, doctor, hospital) -> None:
    patient, _ = await _make_patient(db, mobile="9812340007", full_name="Patient Seven")
    db.add(
        Consent(
            patient_id=patient.id,
            purpose="whatsapp_optin",
            version="1.0",
            granted_at=datetime.now(timezone.utc) - timedelta(days=1),
            withdrawn_at=datetime.now(timezone.utc),
            is_active=False,
        )
    )
    await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    await db.flush()

    counts = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts["sent"] == 0


async def test_sweep_is_idempotent_for_send(db, doctor, hospital) -> None:
    patient, _ = await _make_patient(db, mobile="9812340008", full_name="Patient Eight")
    wa_id = "919812340008"
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=patient.id, link_method="auto_verified_phone"))
    await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    await db.flush()

    counts1 = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts1["sent"] == 1
    counts2 = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts2["sent"] == 0

    checks = (await db.execute(select(WhatsAppNoShowCheck))).scalars().all()
    assert len(checks) == 1


# ── run_reminder_sweep: nudge / escalate progression ────────────────────────


async def test_sweep_nudges_when_within_nudge_window(db, doctor, hospital) -> None:
    patient, _ = await _make_patient(db, mobile="9812340009", full_name="Patient Nine")
    wa_id = "919812340009"
    now = datetime.now(timezone.utc)
    appt = await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=now + timedelta(minutes=20),
    )
    check = WhatsAppNoShowCheck(
        appointment_id=appt.id,
        patient_id=patient.id,
        wa_id=wa_id,
        status=WhatsAppNoShowStatus.sent,
        sent_at=now - timedelta(hours=1, minutes=40),
    )
    db.add(check)
    await db.flush()

    counts = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts == {"sent": 0, "nudged": 1, "escalated": 0}

    await db.refresh(check)
    assert check.status == WhatsAppNoShowStatus.nudged
    assert check.nudged_at is not None


async def test_sweep_escalates_within_escalate_window_and_notifies_front_desk(
    db, doctor, hospital
) -> None:
    patient, _ = await _make_patient(db, mobile="9812340010", full_name="Patient Ten")
    wa_id = "919812340010"
    front_desk_user = User(mobile="9900000010", role=UserRole.front_desk, is_active=True)
    db.add(front_desk_user)
    await db.flush()

    now = datetime.now(timezone.utc)
    appt = await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=now + timedelta(minutes=10),
    )
    check = WhatsAppNoShowCheck(
        appointment_id=appt.id,
        patient_id=patient.id,
        wa_id=wa_id,
        status=WhatsAppNoShowStatus.nudged,
        sent_at=now - timedelta(hours=2),
        nudged_at=now - timedelta(minutes=90),
    )
    db.add(check)
    await db.flush()

    counts = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts == {"sent": 0, "nudged": 0, "escalated": 1}

    await db.refresh(check)
    assert check.status == WhatsAppNoShowStatus.escalated

    notif = (
        await db.execute(select(Notification).where(Notification.user_id == front_desk_user.id))
    ).scalar_one()
    assert notif.event_type == NotificationEventType.whatsapp_noshow_escalated
    assert notif.action_url == "/frontdesk"


async def test_sweep_overdue_sent_check_escalates_directly_without_nudge(
    db, doctor, hospital
) -> None:
    """A badly-delayed tick must escalate immediately, never get stuck mid-cycle."""
    patient, _ = await _make_patient(db, mobile="9812340011", full_name="Patient Eleven")
    wa_id = "919812340011"
    now = datetime.now(timezone.utc)
    appt = await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=now - timedelta(minutes=5),
    )
    check = WhatsAppNoShowCheck(
        appointment_id=appt.id,
        patient_id=patient.id,
        wa_id=wa_id,
        status=WhatsAppNoShowStatus.sent,
        sent_at=now - timedelta(hours=2),
    )
    db.add(check)
    await db.flush()

    counts = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts == {"sent": 0, "nudged": 0, "escalated": 1}

    await db.refresh(check)
    assert check.status == WhatsAppNoShowStatus.escalated
    assert check.nudged_at is None


async def test_sweep_leaves_check_untouched_when_appointment_no_longer_active(
    db, doctor, hospital
) -> None:
    """Resolved through another path (e.g. doctor marked complete) — nothing to do."""
    patient, _ = await _make_patient(db, mobile="9812340012", full_name="Patient Twelve")
    wa_id = "919812340012"
    now = datetime.now(timezone.utc)
    appt = await _make_appointment(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        scheduled_at=now + timedelta(minutes=10),
        appt_status=AppointmentStatus.completed,
    )
    check = WhatsAppNoShowCheck(
        appointment_id=appt.id,
        patient_id=patient.id,
        wa_id=wa_id,
        status=WhatsAppNoShowStatus.sent,
        sent_at=now - timedelta(hours=2),
    )
    db.add(check)
    await db.flush()

    counts = await whatsapp_noshow_service.run_reminder_sweep(db)
    assert counts == {"sent": 0, "nudged": 0, "escalated": 0}

    await db.refresh(check)
    assert check.status == WhatsAppNoShowStatus.sent


# ── handle_inbound_reply via the webhook ────────────────────────────────────


async def test_webhook_button_confirm_resolves_check(client, db, doctor, hospital) -> None:
    patient, _ = await _make_patient(db, mobile="9812340020", full_name="Patient Twenty")
    wa_id = "919812340020"
    appt, check = await _seed_pending_check(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        wa_id=wa_id,
        status=WhatsAppNoShowStatus.sent,
    )

    body, headers = _signed_body(
        _inbound_button_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "Yes / हाँ")
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    await db.refresh(check)
    assert check.status == WhatsAppNoShowStatus.confirmed
    assert check.decision_source == "button"

    await db.refresh(appt)
    assert appt.status == AppointmentStatus.waiting  # untouched by a confirm


async def test_webhook_free_text_decline_cancels_appointment(client, db, doctor, hospital) -> None:
    patient, _ = await _make_patient(db, mobile="9812340021", full_name="Patient TwentyOne")
    wa_id = "919812340021"
    appt, check = await _seed_pending_check(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        wa_id=wa_id,
        status=WhatsAppNoShowStatus.nudged,
    )

    body, headers = _signed_body(_inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "no"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    await db.refresh(check)
    assert check.status == WhatsAppNoShowStatus.declined
    assert check.decision_source == "free_text"

    await db.refresh(appt)
    assert appt.status == AppointmentStatus.cancelled


async def test_webhook_ambiguous_reply_leaves_check_unchanged(client, db, doctor, hospital) -> None:
    patient, _ = await _make_patient(db, mobile="9812340022", full_name="Patient TwentyTwo")
    wa_id = "919812340022"
    _, check = await _seed_pending_check(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        wa_id=wa_id,
        status=WhatsAppNoShowStatus.sent,
    )

    body, headers = _signed_body(
        _inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "haan thoda late ho jaunga")
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    await db.refresh(check)
    assert check.status == WhatsAppNoShowStatus.sent
    assert check.decided_at is None


async def test_webhook_reply_with_no_pending_check_is_noop(client, db: AsyncSession) -> None:
    wa_id = "919812340023"
    body, headers = _signed_body(_inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "yes"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    assert (await db.execute(select(WhatsAppNoShowCheck))).scalars().all() == []


async def test_webhook_multiple_pending_checks_left_untouched(client, db, doctor, hospital) -> None:
    patient, _ = await _make_patient(db, mobile="9812340024", full_name="Patient TwentyFour")
    wa_id = "919812340024"
    _, check1 = await _seed_pending_check(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        wa_id=wa_id,
        status=WhatsAppNoShowStatus.sent,
    )
    _, check2 = await _seed_pending_check(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        wa_id=wa_id,
        status=WhatsAppNoShowStatus.nudged,
    )

    body, headers = _signed_body(_inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "yes"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    await db.refresh(check1)
    await db.refresh(check2)
    assert check1.status == WhatsAppNoShowStatus.sent
    assert check2.status == WhatsAppNoShowStatus.nudged


async def test_webhook_reply_after_escalation_still_resolves(client, db, doctor, hospital) -> None:
    """Escalation is a hand-off, not a dead end — a clear reply still resolves it."""
    patient, _ = await _make_patient(db, mobile="9812340025", full_name="Patient TwentyFive")
    wa_id = "919812340025"
    _, check = await _seed_pending_check(
        db,
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        wa_id=wa_id,
        status=WhatsAppNoShowStatus.escalated,
    )

    body, headers = _signed_body(_inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "yes"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    await db.refresh(check)
    assert check.status == WhatsAppNoShowStatus.confirmed
    assert check.decision_source == "free_text"
