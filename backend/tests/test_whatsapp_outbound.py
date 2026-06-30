"""Tests for the Aria-on-WhatsApp outbound use-case fan-out (Phase 5).

Covers the reusable fan-out layer (``whatsapp_outbound_service``) and its two
wired use cases — report-ready and appointment-confirmation — exercised both
directly and end-to-end through ``notification_service.create_notification``
(report-ready) and ``appointment_service.book_appointment`` (confirmation).

The privacy contract gets explicit assertions: the report-ready WhatsApp body
carries only the secure deep link (never the panel name or any value), and the
deliberately-excluded ``critical_lab_value`` event never produces a send.

Outbound sends are exercised end-to-end except for the actual Graph API call,
monkeypatched at ``whatsapp_service._post_to_graph`` — the same
network-avoidance strategy the other WhatsApp test modules use, capturing the
posted payload so the message body can be asserted on.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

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
from app.services import (
    appointment_service,
    notification_service,
    whatsapp_dispatch_service,
    whatsapp_outbound_service,
    whatsapp_service,
)

_PORTAL_BASE = "https://patient.test"


@pytest.fixture(autouse=True)
def _portal_base(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure an absolute portal base URL so deep links are tappable."""
    monkeypatch.setattr(
        cfg_settings, "WHATSAPP_PATIENT_PORTAL_BASE_URL", _PORTAL_BASE, raising=False
    )


@pytest.fixture
def sent_payloads(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Capture every Graph API payload instead of making a real network call."""
    payloads: list[dict] = []

    async def _fake_post_to_graph(payload: dict) -> dict:
        payloads.append(payload)
        return {"messages": [{"id": f"wamid.mock.{uuid.uuid4().hex}"}]}

    monkeypatch.setattr(whatsapp_service, "_post_to_graph", _fake_post_to_graph)
    return payloads


async def _make_patient(
    db: AsyncSession, *, mobile: str | None, full_name: str, wa_id: str | None = None
) -> Patient:
    """Create a ``Patient`` (optionally with a ``User.mobile`` and a link).

    ``mobile=None`` builds a caregiver-dependent shape: no ``User`` row, so the
    patient has no contactable number unless an explicit ``WhatsAppLink`` is given.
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

    if wa_id is not None:
        db.add(
            WhatsAppLink(
                wa_id=wa_id, patient_id=patient.id, link_method="auto_verified_phone"
            )
        )
        await db.flush()
    return patient


async def _outbound_templates(db: AsyncSession) -> list[WhatsAppMessage]:
    return list(
        (
            await db.execute(
                select(WhatsAppMessage).where(
                    WhatsAppMessage.direction == WhatsAppDirection.outbound.value,
                    WhatsAppMessage.message_type == WhatsAppMessageType.template.value,
                )
            )
        ).scalars().all()
    )


# ── Unit: helpers ────────────────────────────────────────────────────────────


def test_absolute_url_builds_from_relative_path() -> None:
    assert (
        whatsapp_outbound_service._absolute_url("/portal/lab-reports/abc")
        == f"{_PORTAL_BASE}/portal/lab-reports/abc"
    )


def test_absolute_url_passes_through_already_absolute() -> None:
    assert (
        whatsapp_outbound_service._absolute_url("https://x.test/y") == "https://x.test/y"
    )


def test_absolute_url_returns_base_when_no_path() -> None:
    assert whatsapp_outbound_service._absolute_url(None) == _PORTAL_BASE


def test_registry_includes_wired_events_and_excludes_critical_value() -> None:
    assert whatsapp_outbound_service.is_whatsapp_event("lab_report_released")
    assert whatsapp_outbound_service.is_whatsapp_event("appointment_confirmed")
    # The single most important exclusion — a critical lab value must never push.
    assert not whatsapp_outbound_service.is_whatsapp_event("critical_lab_value")


async def test_resolve_wa_id_prefers_link_over_mobile(db: AsyncSession) -> None:
    patient = await _make_patient(
        db, mobile="9812350000", full_name="Linked", wa_id="918888800000"
    )
    assert await whatsapp_outbound_service.resolve_wa_id(db, patient) == "918888800000"


async def test_resolve_wa_id_falls_back_to_mobile(db: AsyncSession) -> None:
    patient = await _make_patient(db, mobile="9812350001", full_name="Mobile Only")
    assert await whatsapp_outbound_service.resolve_wa_id(db, patient) == "919812350001"


async def test_resolve_wa_id_none_when_no_contact(db: AsyncSession) -> None:
    patient = await _make_patient(db, mobile=None, full_name="Dependent")
    assert await whatsapp_outbound_service.resolve_wa_id(db, patient) is None


async def test_has_opted_out_true_after_withdrawal(db: AsyncSession) -> None:
    patient = await _make_patient(db, mobile="9812350002", full_name="Opted Out")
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
    assert await whatsapp_outbound_service.has_opted_out(db, patient.id) is True


async def test_has_opted_out_false_without_withdrawal(db: AsyncSession) -> None:
    patient = await _make_patient(db, mobile="9812350003", full_name="Active")
    assert await whatsapp_outbound_service.has_opted_out(db, patient.id) is False


# ── send_use_case (the registry-gated sender) ───────────────────────────────


async def test_send_use_case_report_ready_deep_link_only(
    db: AsyncSession, sent_payloads: list[dict]
) -> None:
    patient = await _make_patient(
        db, mobile="9812350010", full_name="Report Pat", wa_id="919812350010"
    )
    report_id = uuid.uuid4()
    panel_name = "Complete Blood Count"  # must NOT leak into the WhatsApp body

    msg = await whatsapp_outbound_service.send_use_case(
        db,
        patient=patient,
        event_type="lab_report_released",
        action_url=f"/portal/lab-reports/{report_id}",
        metadata={"lab_report_id": str(report_id), "panel_name": panel_name},
    )

    assert msg is not None
    assert len(sent_payloads) == 1
    payload = sent_payloads[0]
    assert payload["type"] == "template"
    assert payload["template"]["name"] == "report_ready_v1"
    body_param = payload["template"]["components"][0]["parameters"][0]["text"]
    assert body_param == f"{_PORTAL_BASE}/portal/lab-reports/{report_id}"
    # Privacy contract: no test name / clinical value anywhere in the body.
    assert panel_name not in json.dumps(payload)


async def test_send_use_case_skips_critical_lab_value(
    db: AsyncSession, sent_payloads: list[dict]
) -> None:
    patient = await _make_patient(
        db, mobile="9812350011", full_name="Critical Pat", wa_id="919812350011"
    )
    msg = await whatsapp_outbound_service.send_use_case(
        db,
        patient=patient,
        event_type="critical_lab_value",
        action_url="/portal/lab-reports/x",
    )
    assert msg is None
    assert sent_payloads == []


async def test_send_use_case_skips_opted_out_patient(
    db: AsyncSession, sent_payloads: list[dict]
) -> None:
    patient = await _make_patient(
        db, mobile="9812350012", full_name="No Push", wa_id="919812350012"
    )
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

    msg = await whatsapp_outbound_service.send_use_case(
        db,
        patient=patient,
        event_type="lab_report_released",
        action_url="/portal/lab-reports/x",
    )
    assert msg is None
    assert sent_payloads == []


# ── End-to-end: create_notification enqueues, the worker sends ───────────────


async def _queued(db: AsyncSession) -> list[WhatsAppOutboundQueue]:
    return list((await db.execute(select(WhatsAppOutboundQueue))).scalars().all())


async def test_create_notification_enqueues_then_worker_sends_report_ready(
    db: AsyncSession, sent_payloads: list[dict]
) -> None:
    patient = await _make_patient(
        db, mobile="9812350020", full_name="E2E Report", wa_id="919812350020"
    )
    report_id = uuid.uuid4()
    await notification_service.create_notification(
        user_id=patient.user_id,
        event_type="lab_report_released",
        title_en="Lab report ready",
        message_en="Your Complete Blood Count report is now available.",
        db=db,
        action_url=f"/portal/lab-reports/{report_id}",
        metadata={"lab_report_id": str(report_id)},
    )

    # create_notification enqueues (DB-only) — no Meta call on the request path.
    queued = await _queued(db)
    assert len(queued) == 1
    assert queued[0].event_type == "lab_report_released"
    assert queued[0].status == "pending"
    assert sent_payloads == []

    # The background worker drains the queue and sends.
    counts = await whatsapp_dispatch_service.process_queue(db)
    assert counts["sent"] == 1
    templates = await _outbound_templates(db)
    assert len(templates) == 1
    assert templates[0].template_name == "report_ready_v1"
    assert templates[0].wa_id == "919812350020"
    assert (await _queued(db))[0].status == "sent"


async def test_book_appointment_enqueues_then_worker_sends_confirmation(
    db: AsyncSession, sent_payloads: list[dict], doctor, hospital, slot
) -> None:
    patient = await _make_patient(
        db, mobile="9812350030", full_name="Booking Pat", wa_id="919812350030"
    )

    result = await appointment_service.book_appointment(
        patient_id=patient.id,
        doctor_id=doctor.id,
        slot_id=slot.id,
        chief_complaint="cough",
        appt_type="opd",
        db=db,
    )
    assert result["status"] == "confirmed"

    queued = await _queued(db)
    assert len(queued) == 1
    assert queued[0].event_type == "appointment_confirmed"
    assert sent_payloads == []  # booking did not block on a Meta send

    counts = await whatsapp_dispatch_service.process_queue(db)
    assert counts["sent"] == 1
    templates = await _outbound_templates(db)
    assert len(templates) == 1
    assert templates[0].template_name == "appointment_confirmed_v1"
    # Confirmation logistics present; the deep link is the last body param.
    params = [
        p["text"]
        for p in sent_payloads[0]["template"]["components"][0]["parameters"]
    ]
    assert "Dr. Test Doctor" in params
    assert params[-1].startswith(f"{_PORTAL_BASE}/portal/appointments/")


async def test_book_walk_in_does_not_enqueue_confirmation(
    db: AsyncSession, sent_payloads: list[dict], doctor, hospital, slot
) -> None:
    """Walk-ins are at reception already — a templated confirmation would be spam."""
    patient = await _make_patient(
        db, mobile="9812350031", full_name="Walk In", wa_id="919812350031"
    )
    await appointment_service.book_appointment(
        patient_id=patient.id,
        doctor_id=doctor.id,
        slot_id=slot.id,
        chief_complaint=None,
        appt_type="opd",
        db=db,
        is_walk_in=True,
    )
    assert await _queued(db) == []
    assert await _outbound_templates(db) == []
