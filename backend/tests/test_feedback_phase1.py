"""Feedback ecosystem Phase 1 — patient post-appointment loop tests.

Covers the appointment-completion hook (doctor queue-board DONE →
invitation, idempotent on re-fire), the caregiver-aware patient-portal
pending-surveys endpoint (including the deliver-delay window), and the
closed loop: a detractor submission auto-opens a grievance service-
recovery ticket while a promoter submission does not.
"""

from __future__ import annotations

import uuid

import httpx
import pytest
from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings


def _token(role: str, **claims) -> str:
    payload = {"sub": str(uuid.uuid4()), "role": role, **claims}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def _auth(role: str = "admin", **claims) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(role, **claims)}"}


@pytest.fixture
async def appointment(db: AsyncSession, patient_with_consent, doctor, slot, hospital):
    """A booked teleconsult appointment ready to be completed."""
    import datetime as dt

    from app.models.appointment import Appointment, AppointmentStatus, AppointmentType

    patient, _user = patient_with_consent
    appt = Appointment(
        patient_id=patient.id,
        doctor_id=doctor.id,
        slot_id=slot.id,
        hospital_id=hospital.id,
        type=AppointmentType.teleconsult,
        status=AppointmentStatus.confirmed,
        appointment_date=dt.date.today(),
        appointment_time=dt.time(10, 0),
    )
    db.add(appt)
    await db.flush()
    return appt


async def _publish_post_appt_rule(client: httpx.AsyncClient, *, delay_minutes: int = 0) -> dict:
    """Builder shortcut: NPS + likert questions on a published template with
    an appointment_completed trigger rule."""
    questions = []
    for code, scale in (("p1_likert", "likert5"), ("p1_nps", "nps")):
        r = await client.post(
            "/api/feedback/admin/questions",
            headers=_auth(),
            json={
                "code": code,
                "text_en": "How was it?",
                "text_hi": "कैसा रहा?",
                "scale_type": scale,
            },
        )
        assert r.status_code == 201, r.text
        questions.append(r.json())

    r = await client.post(
        "/api/feedback/admin/templates",
        headers=_auth(),
        json={
            "code": "p1_post_appt",
            "name_en": "How was your visit?",
            "name_hi": "आपकी मुलाक़ात कैसी रही?",
            "instrument_type": "micro",
        },
    )
    assert r.status_code == 201, r.text
    template = r.json()
    for i, q in enumerate(questions):
        r = await client.post(
            f"/api/feedback/admin/templates/{template['id']}/questions",
            headers=_auth(),
            json={"question_id": q["id"], "sort_order": i},
        )
        assert r.status_code == 201, r.text
    r = await client.post(
        f"/api/feedback/admin/templates/{template['id']}/publish", headers=_auth()
    )
    assert r.status_code == 200, r.text

    r = await client.post(
        "/api/feedback/admin/trigger-rules",
        headers=_auth(),
        json={
            "name": "Post appointment",
            "event_type": "appointment_completed",
            "template_id": template["id"],
            "delay_minutes": delay_minutes,
        },
    )
    assert r.status_code == 201, r.text
    return template


async def _complete_via_queue_board(client: httpx.AsyncClient, appointment) -> None:
    r = await client.patch(
        f"/api/doctor/queue/{appointment.id}/status",
        headers=_auth("doctor", doctor_id=str(appointment.doctor_id)),
        json={"status": "DONE"},
    )
    assert r.status_code == 200, r.text


# ── Completion hook ────────────────────────────────────────────────────────────


async def test_queue_done_fires_invitation_once(
    client: httpx.AsyncClient, db: AsyncSession, appointment
) -> None:
    from app.models.feedback import FeedbackInvitation

    await _publish_post_appt_rule(client)
    await _complete_via_queue_board(client, appointment)

    invitations = (
        (
            await db.execute(
                select(FeedbackInvitation).where(
                    FeedbackInvitation.appointment_id == appointment.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(invitations) == 1
    assert str(invitations[0].patient_id) == str(appointment.patient_id)
    # Subject attribution rides along for analytics.
    assert str(invitations[0].doctor_id) == str(appointment.doctor_id)

    # Re-firing the same transition (idempotent PATCH) never double-invites —
    # the engine's episode-context dedupe absorbs it.
    await _complete_via_queue_board(client, appointment)
    count = (
        await db.execute(
            select(FeedbackInvitation).where(
                FeedbackInvitation.appointment_id == appointment.id
            )
        )
    ).scalars().all()
    assert len(count) == 1


async def test_completion_without_rules_is_silent(
    client: httpx.AsyncClient, db: AsyncSession, appointment
) -> None:
    """No published rules → completing a visit stays a pure clinical op."""
    from app.models.feedback import FeedbackInvitation

    await _complete_via_queue_board(client, appointment)
    rows = (
        await db.execute(
            select(FeedbackInvitation).where(
                FeedbackInvitation.appointment_id == appointment.id
            )
        )
    ).scalars().all()
    assert rows == []


# ── Patient portal card ────────────────────────────────────────────────────────


async def test_portal_lists_pending_survey_for_owner_only(
    client: httpx.AsyncClient, appointment, patient_with_consent
) -> None:
    patient, _user = patient_with_consent
    await _publish_post_appt_rule(client)
    await _complete_via_queue_board(client, appointment)

    r = await client.get(
        "/api/feedback/portal/invitations",
        headers=_auth("patient", patient_id=str(patient.id)),
    )
    assert r.status_code == 200, r.text
    items = r.json()
    assert len(items) == 1
    assert items[0]["template_name_hi"] == "आपकी मुलाक़ात कैसी रही?"
    assert items[0]["question_count"] == 2
    assert items[0]["token"]

    # A different patient sees nothing.
    r = await client.get(
        "/api/feedback/portal/invitations",
        headers=_auth("patient", patient_id=str(uuid.uuid4())),
    )
    assert r.status_code == 200
    assert r.json() == []


async def test_portal_hides_survey_until_deliver_delay_passes(
    client: httpx.AsyncClient, appointment, patient_with_consent
) -> None:
    patient, _user = patient_with_consent
    await _publish_post_appt_rule(client, delay_minutes=120)
    await _complete_via_queue_board(client, appointment)

    r = await client.get(
        "/api/feedback/portal/invitations",
        headers=_auth("patient", patient_id=str(patient.id)),
    )
    assert r.status_code == 200
    # Invitation exists but deliver_at is 2h out — the card stays quiet.
    assert r.json() == []


# ── Detractor closed loop ──────────────────────────────────────────────────────


async def _submit(
    client: httpx.AsyncClient, db: AsyncSession, appointment, *, likert: float, nps: float
) -> None:
    from app.models.feedback import FeedbackInvitation, FeedbackQuestion

    invitation = (
        await db.execute(
            select(FeedbackInvitation).where(
                FeedbackInvitation.appointment_id == appointment.id
            )
        )
    ).scalar_one()
    survey = (await client.get(f"/api/feedback/invitations/{invitation.token}")).json()
    by_scale = {}
    for q in survey["questions"]:
        question = await db.get(FeedbackQuestion, uuid.UUID(q["question_id"]))
        by_scale[question.scale_type.value] = q["question_id"]

    r = await client.post(
        f"/api/feedback/invitations/{invitation.token}/responses",
        json={
            "answers": [
                {"question_id": by_scale["likert5"], "score": likert},
                {"question_id": by_scale["nps"], "score": nps},
            ],
            "consent_policy_version": "1.0",
        },
    )
    assert r.status_code == 201, r.text


async def test_detractor_submission_opens_recovery_ticket(
    client: httpx.AsyncClient, db: AsyncSession, appointment
) -> None:
    from app.models.feedback import FeedbackInvitation
    from app.models.grievance_ticket import GrievanceStatus, GrievanceTicket

    await _publish_post_appt_rule(client)
    await _complete_via_queue_board(client, appointment)
    await _submit(client, db, appointment, likert=4, nps=3)  # NPS 3 → detractor

    ticket = (
        await db.execute(
            select(GrievanceTicket).where(
                GrievanceTicket.patient_id == appointment.patient_id
            )
        )
    ).scalar_one()
    assert ticket.status == GrievanceStatus.open
    assert ticket.subject.startswith("Service recovery:")
    assert "p1_nps: 3" in ticket.description

    # Invitation back-links the ticket for admin navigation.
    invitation = (
        await db.execute(
            select(FeedbackInvitation).where(
                FeedbackInvitation.appointment_id == appointment.id
            )
        )
    ).scalar_one()
    assert invitation.context["recovery_ticket_id"] == str(ticket.id)


async def test_promoter_submission_opens_no_ticket(
    client: httpx.AsyncClient, db: AsyncSession, appointment
) -> None:
    from app.models.grievance_ticket import GrievanceTicket

    await _publish_post_appt_rule(client)
    await _complete_via_queue_board(client, appointment)
    await _submit(client, db, appointment, likert=5, nps=10)

    tickets = (
        await db.execute(
            select(GrievanceTicket).where(
                GrievanceTicket.patient_id == appointment.patient_id
            )
        )
    ).scalars().all()
    assert tickets == []
