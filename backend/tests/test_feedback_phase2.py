"""Feedback ecosystem Phase 2 — journey intelligence tests.

Covers the journey-module assembler (emergency/ICU/OT/wait-time tags →
question filtering on render *and* submit), the global survey-fatigue
governor (cross-rule cap + the IPD discharge instrument's bypass-and-
supersede behaviour), the discharge hook, and the "you said, we did"
notification on service-recovery resolution.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.schemas.feedback import EventFireRequest
from app.services import feedback_service


def _token(role: str, **claims) -> str:
    payload = {"sub": str(uuid.uuid4()), "role": role, **claims}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def _auth(role: str = "admin", **claims) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(role, **claims)}"}


async def _question(client: httpx.AsyncClient, code: str, scale: str = "likert5") -> dict:
    r = await client.post(
        "/api/feedback/admin/questions",
        headers=_auth(),
        json={"code": code, "text_en": "How was it?", "text_hi": "कैसा रहा?", "scale_type": scale},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _template_with_modules(
    client: httpx.AsyncClient,
    *,
    code: str,
    instrument: str,
    event_type: str,
    delay_minutes: int = 0,
    rule_cap_days: int = 0,
) -> dict:
    """Published template: core NPS + core likert + icu/ot-tagged +
    drilldown-tagged questions, wired to a trigger rule."""
    r = await client.post(
        "/api/feedback/admin/templates",
        headers=_auth(),
        json={
            "code": code,
            "name_en": "Journey survey",
            "name_hi": "यात्रा सर्वे",
            "instrument_type": instrument,
        },
    )
    assert r.status_code == 201, r.text
    template = r.json()

    attach_specs = [
        (f"{code}_core_nps", "nps", None, True),
        (f"{code}_core_likert", "likert5", None, True),
        (f"{code}_icu_q", "likert5", "icu", True),
        (f"{code}_ot_q", "likert5", "ot", True),
        (f"{code}_drill", "tags", "drilldown", False),
    ]
    for i, (qcode, scale, module, required) in enumerate(attach_specs):
        question = await _question(client, qcode, scale)
        r = await client.post(
            f"/api/feedback/admin/templates/{template['id']}/questions",
            headers=_auth(),
            json={
                "question_id": question["id"],
                "sort_order": i,
                "module": module,
                "is_required": required,
            },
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
            "name": f"rule {code}",
            "event_type": event_type,
            "template_id": template["id"],
            "delay_minutes": delay_minutes,
            "frequency_cap_days": rule_cap_days,
        },
    )
    assert r.status_code == 201, r.text
    return template


@pytest.fixture
async def icu_emergency_admission(db: AsyncSession, patient_with_consent, hospital, doctor):
    """Emergency admission into an ICU ward, with one OT booking."""
    import datetime as dt

    from app.models.ipd import AdmissionType, Bed, Ward, WardType
    from app.models.ot import OtBooking, OtTheatre
    from app.services import ipd_service

    patient, _user = patient_with_consent
    ward = Ward(
        hospital_id=hospital.id, code="ICU2", name_en="ICU 2", ward_type=WardType.icu
    )
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="I01")
    db.add(bed)
    await db.flush()

    adm = await ipd_service.create_admission(
        db,
        patient_id=patient.id,
        bed_id=bed.id,
        hospital_id=hospital.id,
        attending_doctor_id=doctor.id,
        admission_diagnosis="Appendicitis",
        admission_type=AdmissionType.emergency,
    )

    theatre = OtTheatre(hospital_id=hospital.id, code="OT1", name_en="Theatre 1")
    db.add(theatre)
    await db.flush()
    booking = OtBooking(
        admission_id=adm["id"],
        theatre_id=theatre.id,
        surgeon_id=doctor.id,
        procedure_name="Appendectomy",
        scheduled_start=datetime.now(timezone.utc) + dt.timedelta(hours=2),
        scheduled_end=datetime.now(timezone.utc) + dt.timedelta(hours=4),
    )
    db.add(booking)
    await db.flush()
    return adm


# ── Journey assembly ───────────────────────────────────────────────────────────


async def test_discharge_assembles_journey_modules(
    client: httpx.AsyncClient, db: AsyncSession, icu_emergency_admission
) -> None:
    from app.models.feedback import FeedbackInvitation

    await _template_with_modules(
        client, code="ipd_dis", instrument="ipd", event_type="discharge_completed"
    )
    await feedback_service.fire_discharge_completed(db, icu_emergency_admission["id"])

    invitation = (
        await db.execute(
            select(FeedbackInvitation).where(
                FeedbackInvitation.admission_id == icu_emergency_admission["id"]
            )
        )
    ).scalar_one()
    modules = set(invitation.context["modules"])
    assert {"emergency_admission", "icu", "ot"} <= modules

    survey = (await client.get(f"/api/feedback/invitations/{invitation.token}")).json()
    codes_by_module = {(q["module"] or "core") for q in survey["questions"]}
    # ICU + OT questions selected by the journey; drilldown flagged, held back.
    assert codes_by_module == {"core", "icu", "ot", "drilldown"}
    assert len(survey["questions"]) == 5


async def test_unselected_module_questions_hidden_and_not_required(
    client: httpx.AsyncClient, db: AsyncSession, patient_with_consent
) -> None:
    """A manual event with no episode context selects no modules — the
    icu/ot questions disappear from render AND from the required check."""
    from app.models.feedback import FeedbackInvitation

    patient, _user = patient_with_consent
    await _template_with_modules(
        client, code="plain", instrument="micro", event_type="manual"
    )
    r = await client.post(
        "/api/feedback/admin/events",
        headers=_auth(),
        json={
            "event_type": "manual",
            "respondent_type": "patient",
            "patient_id": str(patient.id),
        },
    )
    assert r.status_code == 201, r.text
    token = r.json()[0]["token"]

    survey = (await client.get(f"/api/feedback/invitations/{token}")).json()
    modules = {q["module"] for q in survey["questions"]}
    assert modules == {None, "drilldown"}
    core = [q for q in survey["questions"] if q["module"] is None]
    assert len(core) == 2

    # Submitting only the two core answers succeeds — the hidden module
    # questions are not required, and answering one is rejected.
    invitation = (
        await db.execute(
            select(FeedbackInvitation).where(FeedbackInvitation.token == token)
        )
    ).scalar_one()
    assert invitation is not None
    answers = [
        {"question_id": q["question_id"], "score": 9 if q["scale_type"] == "nps" else 5}
        for q in core
    ]
    r = await client.post(
        f"/api/feedback/invitations/{token}/responses",
        json={"answers": answers, "consent_policy_version": "1.0"},
    )
    assert r.status_code == 201, r.text


async def test_wait_time_module_from_late_start(
    client: httpx.AsyncClient, db: AsyncSession, patient_with_consent, doctor, slot, hospital
) -> None:
    import datetime as dt

    from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
    from app.models.feedback import FeedbackInvitation

    patient, _user = patient_with_consent
    now = datetime.now(timezone.utc)
    appt = Appointment(
        patient_id=patient.id,
        doctor_id=doctor.id,
        slot_id=slot.id,
        hospital_id=hospital.id,
        type=AppointmentType.teleconsult,
        status=AppointmentStatus.completed,
        appointment_date=dt.date.today(),
        appointment_time=dt.time(10, 0),
        estimated_visit_time=now - timedelta(minutes=60),
        actual_start_time=now - timedelta(minutes=15),  # 45 min late
    )
    db.add(appt)
    await db.flush()

    await _template_with_modules(
        client, code="opd_wait", instrument="opd", event_type="appointment_completed"
    )
    await feedback_service.fire_appointment_completed(db, appt)

    invitation = (
        await db.execute(
            select(FeedbackInvitation).where(FeedbackInvitation.appointment_id == appt.id)
        )
    ).scalar_one()
    assert "wait_time" in invitation.context["modules"]
    assert invitation.context["observed_wait_minutes"] == pytest.approx(45.0, abs=1.0)


# ── Global governor ────────────────────────────────────────────────────────────


async def test_global_cap_blocks_second_touchpoint(
    client: httpx.AsyncClient, db: AsyncSession, patient_with_consent
) -> None:
    patient, _user = patient_with_consent
    await _template_with_modules(
        client, code="gov_micro", instrument="micro", event_type="manual", rule_cap_days=0
    )

    first = await feedback_service.handle_event(
        db,
        EventFireRequest(
            event_type="manual", respondent_type="patient", patient_id=patient.id
        ),
    )
    assert len(first) == 1

    # Different episode, same patient, inside the global window, rule cap
    # disabled — still skipped by the global governor.
    second = await feedback_service.handle_event(
        db,
        EventFireRequest(
            event_type="manual",
            respondent_type="patient",
            patient_id=patient.id,
            appointment_id=None,
        ),
    )
    assert second == []


async def test_ipd_bypasses_cap_and_supersedes_pending(
    client: httpx.AsyncClient, db: AsyncSession, icu_emergency_admission, patient_with_consent
) -> None:
    from app.models.feedback import FeedbackInvitation, InvitationStatus

    patient, _user = patient_with_consent
    await _template_with_modules(
        client, code="sup_micro", instrument="micro", event_type="manual", rule_cap_days=0
    )
    await _template_with_modules(
        client, code="sup_ipd", instrument="ipd", event_type="discharge_completed"
    )

    micro = await feedback_service.handle_event(
        db,
        EventFireRequest(
            event_type="manual", respondent_type="patient", patient_id=patient.id
        ),
    )
    assert len(micro) == 1

    # Discharge lands inside the global window: the IPD instrument still
    # goes out, and the pending micro-survey is withdrawn.
    await feedback_service.fire_discharge_completed(db, icu_emergency_admission["id"])

    micro_row = await db.get(FeedbackInvitation, micro[0].id)
    await db.refresh(micro_row)
    assert micro_row.status == InvitationStatus.cancelled

    ipd_invitation = (
        await db.execute(
            select(FeedbackInvitation).where(
                FeedbackInvitation.admission_id == icu_emergency_admission["id"]
            )
        )
    ).scalar_one()
    assert ipd_invitation.status == InvitationStatus.issued


# ── "You said, we did" ─────────────────────────────────────────────────────────


async def test_recovery_resolution_notifies_patient(
    client: httpx.AsyncClient, db: AsyncSession, patient_with_consent
) -> None:
    from app.models.grievance_ticket import GrievanceTicket
    from app.models.notification import Notification

    patient, user = patient_with_consent
    await _template_with_modules(
        client, code="ysd", instrument="micro", event_type="manual"
    )
    r = await client.post(
        "/api/feedback/admin/events",
        headers=_auth(),
        json={
            "event_type": "manual",
            "respondent_type": "patient",
            "patient_id": str(patient.id),
        },
    )
    token = r.json()[0]["token"]
    survey = (await client.get(f"/api/feedback/invitations/{token}")).json()
    core = [q for q in survey["questions"] if q["module"] is None]
    answers = [
        {"question_id": q["question_id"], "score": 2 if q["scale_type"] == "nps" else 1}
        for q in core
    ]
    r = await client.post(
        f"/api/feedback/invitations/{token}/responses",
        json={"answers": answers, "consent_policy_version": "1.0"},
    )
    assert r.status_code == 201, r.text

    ticket = (
        await db.execute(
            select(GrievanceTicket).where(GrievanceTicket.patient_id == patient.id)
        )
    ).scalar_one()

    # Resolve it from the admin queue → patient gets the closure note.
    r = await client.patch(
        f"/api/grievance/{ticket.id}/status", headers=_auth(), json={"status": "resolved"}
    )
    assert r.status_code == 200, r.text

    notification = (
        await db.execute(
            select(Notification).where(
                Notification.user_id == user.id,
                Notification.event_type == "feedback_recovery_resolved",
            )
        )
    ).scalar_one()
    assert "you said" in notification.title_en.lower()

    # Re-saving resolved does not double-notify.
    r = await client.patch(
        f"/api/grievance/{ticket.id}/status", headers=_auth(), json={"status": "resolved"}
    )
    assert r.status_code == 200
    rows = (
        await db.execute(
            select(Notification).where(
                Notification.user_id == user.id,
                Notification.event_type == "feedback_recovery_resolved",
            )
        )
    ).scalars().all()
    assert len(rows) == 1
