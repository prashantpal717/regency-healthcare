"""Feedback ecosystem Phase 5 — leadership XM command centre tests.

Covers RBAC on the XM surface, the executive overview math (NPS, eNPS,
ops score, response rate, recovery stats), the department matrix with
k-anonymity carried through, top-theme ranking, the recovery queue's
SLA flags, and idempotent implicit-signal ingestion.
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
from app.services import feedback_service, feedback_xm_service


def _token(role: str, user_id: uuid.UUID | None = None, **claims) -> str:
    payload = {"sub": str(user_id or uuid.uuid4()), "role": role, **claims}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def _auth(role: str = "admin", **claims) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(role, **claims)}"}


@pytest.fixture
async def org(db: AsyncSession, hospital):
    """One department with three employees for pulse cohort data."""
    from app.models.employee import Department, Employee, EmployeeStatus, EmploymentType
    from app.models.user import User, UserRole

    nursing = Department(hospital_id=hospital.id, name_en="Nursing", code="NUR")
    db.add(nursing)
    await db.flush()
    employees = []
    for i in range(3):
        user = User(mobile=f"96666000{i:02d}", role=UserRole.employee, is_active=True)
        db.add(user)
        await db.flush()
        emp = Employee(
            hospital_id=hospital.id,
            department_id=nursing.id,
            user_id=user.id,
            employee_code=f"P5E{i}",
            full_name=f"Employee {i}",
            employment_type=EmploymentType.full_time,
            status=EmployeeStatus.active,
            is_active=True,
        )
        db.add(emp)
        employees.append(emp)
    await db.flush()
    return {"nursing": nursing, "employees": employees}


async def _pulse_data(client: httpx.AsyncClient, db: AsyncSession) -> None:
    """Publish a pulse (likert + NPS), run the cycle, answer all three
    (likert 4; NPS 9/9/3 → eNPS 33)."""
    from app.models.feedback import FeedbackInvitation, RespondentType

    r = await client.post(
        "/api/feedback/admin/templates",
        headers=_auth(),
        json={
            "code": "xm_pulse", "name_en": "Pulse", "name_hi": "पल्स",
            "instrument_type": "pulse",
        },
    )
    template = r.json()
    for i, scale in enumerate(["likert5", "nps"]):
        q = await client.post(
            "/api/feedback/admin/questions",
            headers=_auth(),
            json={
                "code": f"xm_pulse_q{i}", "text_en": "How is work?",
                "text_hi": "काम कैसा है?", "scale_type": scale,
            },
        )
        await client.post(
            f"/api/feedback/admin/templates/{template['id']}/questions",
            headers=_auth(),
            json={"question_id": q.json()["id"], "sort_order": i},
        )
    await client.post(f"/api/feedback/admin/templates/{template['id']}/publish", headers=_auth())
    await client.post(
        "/api/feedback/admin/trigger-rules",
        headers=_auth(),
        json={
            "name": "xm pulse", "event_type": "pulse_cycle",
            "template_id": template["id"], "frequency_cap_days": 14,
        },
    )
    await feedback_service.run_cycle_sweep(db)

    invitations = (
        (
            await db.execute(
                select(FeedbackInvitation).where(
                    FeedbackInvitation.respondent_type == RespondentType.employee
                )
            )
        )
        .scalars()
        .all()
    )
    nps_iter = iter([9, 9, 3])
    for invitation in invitations:
        survey = (await client.get(f"/api/feedback/invitations/{invitation.token}")).json()
        nps = next(nps_iter)
        answers = [
            {
                "question_id": q["question_id"],
                "score": 4 if q["scale_type"] == "likert5" else nps,
            }
            for q in survey["questions"]
        ]
        r = await client.post(
            f"/api/feedback/invitations/{invitation.token}/responses",
            json={"answers": answers},
        )
        assert r.status_code == 201, r.text


async def test_xm_rbac(client: httpx.AsyncClient) -> None:
    for path in ("/api/feedback/xm/overview", "/api/feedback/xm/matrix",
                 "/api/feedback/xm/themes", "/api/feedback/xm/recovery-queue"):
        assert (await client.get(path)).status_code == 401
        assert (await client.get(path, headers=_auth("nurse"))).status_code == 403
        assert (
            await client.get(path, headers=_auth("leadership_analytics"))
        ).status_code == 200


async def test_overview_and_matrix(
    client: httpx.AsyncClient, db: AsyncSession, org, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _pulse_data(client, db)
    monkeypatch.setattr(settings, "FEEDBACK_K_MIN", 3)

    r = await client.get("/api/feedback/xm/overview", headers=_auth("leadership_analytics"))
    assert r.status_code == 200, r.text
    overview = r.json()
    assert overview["enps"] == 33          # 2 promoters − 1 detractor of 3
    assert overview["invitations_sent"] == 3
    assert overview["responses"] == 3
    assert overview["response_rate"] == 100
    assert overview["patient_nps"] is None  # no patient responses yet

    r = await client.get("/api/feedback/xm/matrix", headers=_auth("leadership_analytics"))
    matrix = r.json()
    nursing = next(row for row in matrix if row["department_name"] == "Nursing")
    assert nursing["pulse_avg"] == 4.0
    assert nursing["enps"] == 33
    assert nursing["pulse_suppressed"] is False

    # Raising the k floor suppresses the same row for leadership too.
    monkeypatch.setattr(settings, "FEEDBACK_K_MIN", 5)
    r = await client.get("/api/feedback/xm/matrix", headers=_auth("leadership_analytics"))
    nursing = next(row for row in r.json() if row["department_name"] == "Nursing")
    assert nursing["pulse_suppressed"] is True
    assert nursing["pulse_avg"] is None


async def test_recovery_queue_sla_flags(
    client: httpx.AsyncClient, db: AsyncSession, doctor
) -> None:
    from app.models.grievance_ticket import GrievanceTicket

    # An urgent ops flag opens a work item…
    r = await client.post(
        "/api/feedback/doctor/ops-flags",
        headers=_auth("doctor", doctor_id=str(doctor.id)),
        json={"category": "equipment", "severity": "urgent", "note": "Ventilator alarm fault"},
    )
    assert r.status_code == 201

    # …and an aged one breaches the 72h SLA.
    ticket = (
        await db.execute(select(GrievanceTicket).order_by(GrievanceTicket.created_at))
    ).scalars().first()
    await db.execute(
        GrievanceTicket.__table__.update()
        .where(GrievanceTicket.id == ticket.id)
        .values(created_at=datetime.now(timezone.utc) - timedelta(hours=100))
    )
    await db.commit()
    db.expire_all()  # expire_on_commit=False would serve the stale created_at

    r = await client.get("/api/feedback/xm/recovery-queue", headers=_auth("admin"))
    queue = r.json()
    assert len(queue) == 1
    assert queue[0]["sla_breached"] is True
    assert queue[0]["assigned"] is False


async def test_implicit_ingestion_idempotent_and_themes(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    from app.models.feedback import FeedbackSignal, FeedbackSignalSource

    # A public patient grievance (not a feedback work item).
    r = await client.post(
        "/api/grievance",
        json={
            "submitter_name": "A Patient",
            "submitter_email": "someone@example.com",
            "subject": "Parking chaos",
            "description": "Could not find parking for 40 minutes.",
        },
    )
    assert r.status_code == 201, r.text

    counts = await feedback_xm_service.ingest_implicit_signals(db)
    assert counts["grievance"] == 1
    counts = await feedback_xm_service.ingest_implicit_signals(db)
    assert counts == {"grievance": 0, "voice": 0}  # idempotent

    signals = (
        await db.execute(
            select(FeedbackSignal).where(
                FeedbackSignal.source == FeedbackSignalSource.grievance
            )
        )
    ).scalars().all()
    assert len(signals) == 1

    themes = (
        await client.get("/api/feedback/xm/themes", headers=_auth("leadership_analytics"))
    ).json()
    assert {"theme": "grievance", "count": 1} in themes
