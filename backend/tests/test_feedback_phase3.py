"""Feedback ecosystem Phase 3 — employee cycles, k-anonymity, recognition.

Covers the service-relationship graph (edge guards + scorecard cycle
issuance with provider-department subject attribution), the pulse cycle
(all-employee issuance, cadence idempotency, eNPS math), the k-anonymity
suppression in the summary query layer, and the identified recognition
feed (RBAC + no self-fives).
"""

from __future__ import annotations

import uuid

import httpx
import pytest
from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services import feedback_admin_service, feedback_service


def _token(role: str, user_id: uuid.UUID | None = None) -> str:
    payload = {"sub": str(user_id or uuid.uuid4()), "role": role}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def _auth(role: str = "admin", user_id: uuid.UUID | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(role, user_id)}"}


async def _published_template(
    client: httpx.AsyncClient, *, code: str, instrument: str, scales: list[str]
) -> dict:
    r = await client.post(
        "/api/feedback/admin/templates",
        headers=_auth(),
        json={
            "code": code,
            "name_en": "Team survey",
            "name_hi": "टीम सर्वे",
            "instrument_type": instrument,
        },
    )
    assert r.status_code == 201, r.text
    template = r.json()
    for i, scale in enumerate(scales):
        q = await client.post(
            "/api/feedback/admin/questions",
            headers=_auth(),
            json={
                "code": f"{code}_q{i}",
                "text_en": "How did we do?",
                "text_hi": "हमने कैसा किया?",
                "scale_type": scale,
                "population": "employee",
            },
        )
        assert q.status_code == 201, q.text
        r2 = await client.post(
            f"/api/feedback/admin/templates/{template['id']}/questions",
            headers=_auth(),
            json={"question_id": q.json()["id"], "sort_order": i},
        )
        assert r2.status_code == 201, r2.text
    r = await client.post(
        f"/api/feedback/admin/templates/{template['id']}/publish", headers=_auth()
    )
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
async def org(db: AsyncSession, hospital):
    """Two departments (facilities → serves → nursing) with linked users:
    3 nursing raters + 1 facilities employee."""
    from app.models.employee import Department, Employee, EmployeeStatus, EmploymentType
    from app.models.user import User, UserRole

    facilities = Department(hospital_id=hospital.id, name_en="Facilities", code="FAC")
    nursing = Department(hospital_id=hospital.id, name_en="Nursing", code="NUR")
    db.add_all([facilities, nursing])
    await db.flush()

    def _mk(i: int, dept) -> tuple[User, Employee]:
        user = User(mobile=f"98888000{i:02d}", role=UserRole.employee, is_active=True)
        db.add(user)
        return user, dept

    employees: list[Employee] = []
    users: list[User] = []
    specs = [(0, nursing), (1, nursing), (2, nursing), (3, facilities)]
    for i, dept in specs:
        user = User(mobile=f"98888000{i:02d}", role=UserRole.employee, is_active=True)
        db.add(user)
        await db.flush()
        emp = Employee(
            hospital_id=hospital.id,
            department_id=dept.id,
            user_id=user.id,
            employee_code=f"EMP{i}",
            full_name=f"Employee {i}",
            employment_type=EmploymentType.full_time,
            status=EmployeeStatus.active,
            is_active=True,
        )
        db.add(emp)
        employees.append(emp)
        users.append(user)
    await db.flush()
    return {
        "facilities": facilities,
        "nursing": nursing,
        "employees": employees,  # 0..2 nursing, 3 facilities
        "users": users,
    }


# ── Service graph + scorecard cycle ───────────────────────────────────────────


async def test_service_edge_guards(client: httpx.AsyncClient, org) -> None:
    template = await _published_template(
        client, code="sc_guard", instrument="scorecard", scales=["likert5"]
    )
    # Self-edge rejected.
    r = await client.post(
        "/api/feedback/admin/service-edges",
        headers=_auth(),
        json={
            "provider_department_id": str(org["facilities"].id),
            "consumer_department_id": str(org["facilities"].id),
            "template_id": template["id"],
        },
    )
    assert r.status_code == 422

    # Non-scorecard template rejected.
    pulse_tpl = await _published_template(
        client, code="sc_wrong", instrument="pulse", scales=["likert5"]
    )
    r = await client.post(
        "/api/feedback/admin/service-edges",
        headers=_auth(),
        json={
            "provider_department_id": str(org["facilities"].id),
            "consumer_department_id": str(org["nursing"].id),
            "template_id": pulse_tpl["id"],
        },
    )
    assert r.status_code == 422

    # Happy path + duplicate rejected.
    good = {
        "provider_department_id": str(org["facilities"].id),
        "consumer_department_id": str(org["nursing"].id),
        "template_id": template["id"],
    }
    r = await client.post("/api/feedback/admin/service-edges", headers=_auth(), json=good)
    assert r.status_code == 201, r.text
    r = await client.post("/api/feedback/admin/service-edges", headers=_auth(), json=good)
    assert r.status_code == 422


async def test_scorecard_cycle_issues_to_consumer_with_subject(
    client: httpx.AsyncClient, db: AsyncSession, org
) -> None:
    from app.models.feedback import FeedbackInvitation

    template = await _published_template(
        client, code="sc_cycle", instrument="scorecard", scales=["likert5"]
    )
    r = await client.post(
        "/api/feedback/admin/service-edges",
        headers=_auth(),
        json={
            "provider_department_id": str(org["facilities"].id),
            "consumer_department_id": str(org["nursing"].id),
            "template_id": template["id"],
        },
    )
    assert r.status_code == 201

    counts = await feedback_service.run_cycle_sweep(db)
    assert counts["scorecards"] == 3  # the three nursing raters

    invitations = (
        (await db.execute(select(FeedbackInvitation))).scalars().all()
    )
    assert all(
        i.context["subject_department_id"] == str(org["facilities"].id) for i in invitations
    )

    # Cadence gate: an immediate re-sweep issues nothing.
    counts = await feedback_service.run_cycle_sweep(db)
    assert counts["scorecards"] == 0

    # Submitting attributes the response to the PROVIDER department.
    from app.models.feedback import FeedbackResponse

    token = invitations[0].token
    survey = (await client.get(f"/api/feedback/invitations/{token}")).json()
    r = await client.post(
        f"/api/feedback/invitations/{token}/responses",
        json={"answers": [{"question_id": survey["questions"][0]["question_id"], "score": 4}]},
    )
    assert r.status_code == 201, r.text
    response = (
        await db.execute(
            select(FeedbackResponse).where(
                FeedbackResponse.invitation_id == invitations[0].id
            )
        )
    ).scalar_one()
    assert response.department_id == org["facilities"].id


# ── Pulse cycle + k-anonymity ─────────────────────────────────────────────────


async def test_pulse_cycle_and_k_anonymous_summary(
    client: httpx.AsyncClient, db: AsyncSession, org, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.models.feedback import FeedbackInvitation, RespondentType

    template = await _published_template(
        client, code="pulse14", instrument="pulse", scales=["likert5", "nps"]
    )
    r = await client.post(
        "/api/feedback/admin/trigger-rules",
        headers=_auth(),
        json={
            "name": "Fortnightly pulse",
            "event_type": "pulse_cycle",
            "template_id": template["id"],
            "frequency_cap_days": 14,
        },
    )
    assert r.status_code == 201, r.text

    counts = await feedback_service.run_cycle_sweep(db)
    assert counts["pulses"] == 4  # every active employee
    counts = await feedback_service.run_cycle_sweep(db)
    assert counts["pulses"] == 0  # cadence gate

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

    # All three nursing employees answer (likert 4, NPS 9/9/3 → eNPS 33);
    # the lone facilities employee answers too (n=1 → suppressed).
    nps_scores = iter([9, 9, 3, 10])
    for invitation in invitations:
        survey = (await client.get(f"/api/feedback/invitations/{invitation.token}")).json()
        answers = []
        nps = next(nps_scores)
        for q in survey["questions"]:
            answers.append(
                {
                    "question_id": q["question_id"],
                    "score": 4 if q["scale_type"] == "likert5" else nps,
                }
            )
        r = await client.post(
            f"/api/feedback/invitations/{invitation.token}/responses",
            json={"answers": answers},
        )
        assert r.status_code == 201, r.text

    monkeypatch.setattr(settings, "FEEDBACK_K_MIN", 3)
    rows = await feedback_admin_service.pulse_summary(db, days=30)
    by_name = {r["department_name"]: r for r in rows}

    nursing = by_name["Nursing"]
    assert nursing["suppressed"] is False
    assert nursing["responses"] == 3
    assert nursing["avg_score"] == 4.0
    assert nursing["enps"] == 33  # 2 promoters − 1 detractor of 3

    facilities = by_name["Facilities"]
    assert facilities["suppressed"] is True
    assert facilities["avg_score"] is None and facilities["enps"] is None


async def test_employee_invitations_endpoint(
    client: httpx.AsyncClient, db: AsyncSession, org
) -> None:
    template = await _published_template(
        client, code="ess_pulse", instrument="pulse", scales=["likert5"]
    )
    r = await client.post(
        "/api/feedback/admin/trigger-rules",
        headers=_auth(),
        json={
            "name": "Pulse",
            "event_type": "pulse_cycle",
            "template_id": template["id"],
            "frequency_cap_days": 14,
        },
    )
    assert r.status_code == 201
    await feedback_service.run_cycle_sweep(db)

    user = org["users"][0]
    r = await client.get(
        "/api/feedback/employee/invitations", headers=_auth("employee", user.id)
    )
    assert r.status_code == 200, r.text
    items = r.json()
    assert len(items) == 1
    assert items[0]["template_name_hi"] == "टीम सर्वे"

    # A staff account with no employee record is refused.
    r = await client.get("/api/feedback/employee/invitations", headers=_auth("employee"))
    assert r.status_code == 403


# ── Recognition feed ───────────────────────────────────────────────────────────


async def test_recognition_send_and_feed(client: httpx.AsyncClient, org) -> None:
    sender_user = org["users"][0]
    recipient = org["employees"][3]

    r = await client.post(
        "/api/feedback/employee/recognitions",
        headers=_auth("employee", sender_user.id),
        json={
            "to_employee_id": str(recipient.id),
            "message": "Spotless ward turnaround today — thank you!",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["to_name"] == "Employee 3"

    # No self-fives.
    me = org["employees"][0]
    r = await client.post(
        "/api/feedback/employee/recognitions",
        headers=_auth("employee", sender_user.id),
        json={"to_employee_id": str(me.id), "message": "I am great honestly"},
    )
    assert r.status_code == 422

    feed = await client.get(
        "/api/feedback/employee/recognitions", headers=_auth("employee", sender_user.id)
    )
    assert feed.status_code == 200
    assert len(feed.json()) == 1
    assert feed.json()[0]["from_name"] == "Employee 0"

    # The colleagues picker excludes the caller.
    colleagues = await client.get(
        "/api/feedback/employee/colleagues", headers=_auth("employee", sender_user.id)
    )
    names = [c["full_name"] for c in colleagues.json()]
    assert "Employee 0" not in names and "Employee 3" in names
