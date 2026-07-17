"""Feedback ecosystem Phase 4 — 360 slates, doctor ops-flags, digest.

Covers the slate lifecycle (guards, nomination, approval with service-
graph auto-raters + invitation issuance), the subject view's anonymity
floors, the HITL synthesis gate (pending drafts invisible to the
subject until accepted), doctor ops-flags (signal + urgent work item),
and the doctor digest math (NPS, domains, specialty comparison).
"""

from __future__ import annotations

import uuid

import httpx
import pytest
from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings


def _token(role: str, user_id: uuid.UUID | None = None, **claims) -> str:
    payload = {"sub": str(user_id or uuid.uuid4()), "role": role, **claims}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def _auth(role: str = "admin", user_id: uuid.UUID | None = None, **claims) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(role, user_id, **claims)}"}


async def _three_sixty_template(client: httpx.AsyncClient, *, code: str = "t360") -> dict:
    r = await client.post(
        "/api/feedback/admin/templates",
        headers=_auth(),
        json={
            "code": code,
            "name_en": "360 review",
            "name_hi": "360 समीक्षा",
            "instrument_type": "three_sixty",
        },
    )
    assert r.status_code == 201, r.text
    template = r.json()
    for i, (qcode, scale) in enumerate(
        [(f"{code}_collab", "likert5"), (f"{code}_verbatim", "text")]
    ):
        q = await client.post(
            "/api/feedback/admin/questions",
            headers=_auth(),
            json={
                "code": qcode,
                "text_en": "How is collaboration?",
                "text_hi": "सहयोग कैसा है?",
                "scale_type": scale,
                "population": "employee",
            },
        )
        assert q.status_code == 201, q.text
        r2 = await client.post(
            f"/api/feedback/admin/templates/{template['id']}/questions",
            headers=_auth(),
            json={"question_id": q.json()["id"], "sort_order": i, "is_required": i == 0},
        )
        assert r2.status_code == 201, r2.text
    r = await client.post(
        f"/api/feedback/admin/templates/{template['id']}/publish", headers=_auth()
    )
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
async def org(db: AsyncSession, hospital):
    """HR dept (subject's) serving Nursing via a service edge; 5 employees:
    subject (HR), manager (HR), 3 nursing peers."""
    from app.models.employee import Department, Employee, EmployeeStatus, EmploymentType
    from app.models.feedback import (
        ServiceRelationship,
        SurveyInstrumentType,
        SurveyTemplate,
        SurveyTemplateStatus,
    )
    from app.models.user import User, UserRole

    hr = Department(hospital_id=hospital.id, name_en="Human Resources", code="HR")
    nursing = Department(hospital_id=hospital.id, name_en="Nursing", code="NUR")
    db.add_all([hr, nursing])
    await db.flush()

    employees = []
    users = []
    specs = [(0, hr), (1, hr), (2, nursing), (3, nursing), (4, nursing)]
    for i, dept in specs:
        user = User(mobile=f"97777000{i:02d}", role=UserRole.employee, is_active=True)
        db.add(user)
        await db.flush()
        emp = Employee(
            hospital_id=hospital.id,
            department_id=dept.id,
            user_id=user.id,
            employee_code=f"P4E{i}",
            full_name=f"Employee {i}",
            employment_type=EmploymentType.full_time,
            status=EmployeeStatus.active,
            is_active=True,
        )
        db.add(emp)
        employees.append(emp)
        users.append(user)
    await db.flush()

    # Scorecard edge HR → Nursing so approval auto-adds a nursing rater.
    scorecard = SurveyTemplate(
        code="edge_sc",
        name_en="Scorecard",
        name_hi="स्कोरकार्ड",
        instrument_type=SurveyInstrumentType.scorecard,
        status=SurveyTemplateStatus.published,
    )
    db.add(scorecard)
    await db.flush()
    edge = ServiceRelationship(
        provider_department_id=hr.id,
        consumer_department_id=nursing.id,
        template_id=scorecard.id,
    )
    db.add(edge)
    await db.flush()
    return {"hr": hr, "nursing": nursing, "employees": employees, "users": users}


async def _approved_slate(client: httpx.AsyncClient, org, template: dict) -> dict:
    subject, manager = org["employees"][0], org["employees"][1]
    r = await client.post(
        "/api/feedback/admin/review-slates",
        headers=_auth(),
        json={"subject_employee_id": str(subject.id), "template_id": template["id"]},
    )
    assert r.status_code == 201, r.text
    slate = r.json()
    for employee, relation in [(subject, "self"), (manager, "manager")]:
        r = await client.post(
            f"/api/feedback/admin/review-slates/{slate['id']}/raters",
            headers=_auth(),
            json={"rater_employee_id": str(employee.id), "relation": relation},
        )
        assert r.status_code == 201, r.text
    r = await client.post(
        f"/api/feedback/admin/review-slates/{slate['id']}/approve", headers=_auth()
    )
    assert r.status_code == 200, r.text
    return r.json()


# ── Slate lifecycle ────────────────────────────────────────────────────────────


async def test_slate_guards(client: httpx.AsyncClient, org) -> None:
    template = await _three_sixty_template(client, code="guard360")
    subject = org["employees"][0]

    # Non-three_sixty template rejected.
    micro = await client.post(
        "/api/feedback/admin/templates",
        headers=_auth(),
        json={
            "code": "not360", "name_en": "Micro",
            "name_hi": "माइक्रो", "instrument_type": "micro",
        },
    )
    r = await client.post(
        "/api/feedback/admin/review-slates",
        headers=_auth(),
        json={"subject_employee_id": str(subject.id), "template_id": micro.json()["id"]},
    )
    assert r.status_code == 422

    # Happy path; second open slate for same subject rejected.
    r = await client.post(
        "/api/feedback/admin/review-slates",
        headers=_auth(),
        json={"subject_employee_id": str(subject.id), "template_id": template["id"]},
    )
    assert r.status_code == 201, r.text
    slate = r.json()
    r = await client.post(
        "/api/feedback/admin/review-slates",
        headers=_auth(),
        json={"subject_employee_id": str(subject.id), "template_id": template["id"]},
    )
    assert r.status_code == 422

    # Approve without raters rejected; non-self relation on subject rejected.
    r = await client.post(
        f"/api/feedback/admin/review-slates/{slate['id']}/approve", headers=_auth()
    )
    assert r.status_code == 422
    r = await client.post(
        f"/api/feedback/admin/review-slates/{slate['id']}/raters",
        headers=_auth(),
        json={"rater_employee_id": str(subject.id), "relation": "peer"},
    )
    assert r.status_code == 422


async def test_approval_autoadds_graph_rater_and_issues_invitations(
    client: httpx.AsyncClient, org
) -> None:
    template = await _three_sixty_template(client, code="auto360")
    slate = await _approved_slate(client, org, template)

    relations = sorted(r["relation"] for r in slate["raters"])
    # self + manager nominated, cross_department auto-added from the edge.
    assert relations == ["cross_department", "manager", "self"]
    assert all(r["invitation_status"] == "issued" for r in slate["raters"])

    # The auto-added rater is a nursing employee.
    nursing_ids = {str(e.id) for e in org["employees"][2:]}
    auto = next(r for r in slate["raters"] if r["relation"] == "cross_department")
    assert auto["rater_employee_id"] in nursing_ids


# ── Subject view: anonymity floors + HITL synthesis ───────────────────────────


async def test_subject_view_thresholds_and_synthesis_gate(
    client: httpx.AsyncClient, db: AsyncSession, org
) -> None:
    from app.models.feedback import FeedbackInvitation

    template = await _three_sixty_template(client, code="floors360")
    slate = await _approved_slate(client, org, template)
    subject_user = org["users"][0]

    # Everyone answers (self, manager, one cross-dept peer): likert 4 +
    # a verbatim.
    for rater in slate["raters"]:
        invitation = (
            await db.execute(
                select(FeedbackInvitation).where(
                    FeedbackInvitation.context["slate_id"].as_string() == slate["id"],
                    FeedbackInvitation.employee_id == uuid.UUID(rater["rater_employee_id"]),
                )
            )
        ).scalar_one()
        survey = (await client.get(f"/api/feedback/invitations/{invitation.token}")).json()
        answers = []
        for q in survey["questions"]:
            if q["scale_type"] == "likert5":
                answers.append({"question_id": q["question_id"], "score": 4})
            else:
                answers.append(
                    {
                        "question_id": q["question_id"],
                        "value_text": "Great collaborator, slow on email.",
                    }
                )
        r = await client.post(
            f"/api/feedback/invitations/{invitation.token}/responses",
            json={"answers": answers},
        )
        assert r.status_code == 201, r.text

    r = await client.get(
        "/api/feedback/employee/my-360", headers=_auth("employee", subject_user.id)
    )
    assert r.status_code == 200, r.text
    items = r.json()
    assert len(items) == 1
    by_relation = {row["relation"]: row for row in items[0]["relations"]}

    # Identified relations surface at n=1; anonymous ones stay suppressed
    # below their floors (1 cross-dept < 3; 0 peers; 0 upward < 5).
    assert by_relation["self"]["avg_score"] == 4.0
    assert by_relation["manager"]["avg_score"] == 4.0
    assert by_relation["cross_department"]["suppressed"] is True
    assert by_relation["upward"]["suppressed"] is True
    # No verbatims anywhere in the subject payload.
    assert "slow on email" not in r.text

    # HITL: draft synthesis → pending → invisible to subject; accept → visible.
    r = await client.post(
        f"/api/feedback/admin/review-slates/{slate['id']}/synthesis/draft", headers=_auth()
    )
    assert r.status_code == 200, r.text
    assert r.json()["synthesis_status"] == "pending"

    r = await client.get(
        "/api/feedback/employee/my-360", headers=_auth("employee", subject_user.id)
    )
    assert r.json()[0]["synthesis"] is None

    r = await client.post(
        f"/api/feedback/admin/review-slates/{slate['id']}/synthesis/decision",
        headers=_auth(),
        json={"accept": True},
    )
    assert r.status_code == 200
    r = await client.get(
        "/api/feedback/employee/my-360", headers=_auth("employee", subject_user.id)
    )
    assert r.json()[0]["synthesis"]


# ── Doctor ops-flags ───────────────────────────────────────────────────────────


async def test_ops_flag_routine_and_urgent(
    client: httpx.AsyncClient, db: AsyncSession, doctor, org
) -> None:
    from app.models.feedback import FeedbackSignal, FeedbackSignalSource
    from app.models.grievance_ticket import GrievanceTicket

    headers = _auth("doctor", doctor_id=str(doctor.id))

    # Routine flag → signal only.
    r = await client.post(
        "/api/feedback/doctor/ops-flags",
        headers=headers,
        json={
            "category": "lab_tat",
            "department_id": str(org["nursing"].id),
            "rating": 2,
            "note": "Morning collection reports landing after 4pm all week",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["ticket_id"] is None

    # Patient-safety flag → signal + immediate work item.
    r = await client.post(
        "/api/feedback/doctor/ops-flags",
        headers=headers,
        json={"category": "patient_safety", "severity": "urgent", "note": "O2 line issue in OT-2"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["ticket_id"] is not None

    signals = (
        await db.execute(
            select(FeedbackSignal).where(
                FeedbackSignal.source == FeedbackSignalSource.ops_flag
            )
        )
    ).scalars().all()
    assert len(signals) == 2
    ticket = (
        await db.execute(
            select(GrievanceTicket).where(
                GrievanceTicket.subject.like("Ops flag%")
            )
        )
    ).scalar_one()
    assert "O2 line" in ticket.description

    # Bad category rejected.
    r = await client.post(
        "/api/feedback/doctor/ops-flags", headers=headers, json={"category": "vibes"}
    )
    assert r.status_code == 422


# ── Doctor digest ──────────────────────────────────────────────────────────────


async def test_doctor_digest_math(
    client: httpx.AsyncClient,
    db: AsyncSession,
    doctor,
    patient_with_consent,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patient, _user = patient_with_consent
    # Three surveys to one patient in one test — park the fatigue governor.
    monkeypatch.setattr(settings, "FEEDBACK_GLOBAL_CAP_DAYS", 0)

    # Publish a micro template with NPS + a domained likert, fire manual
    # events with doctor attribution, and answer 9 / 7 / 3 (NPS = 33−33=0
    # → wait: 1 promoter, 1 passive, 1 detractor of 3 → NPS 0).
    r = await client.post(
        "/api/feedback/admin/templates",
        headers=_auth(),
        json={
            "code": "digest_t", "name_en": "Visit",
            "name_hi": "विज़िट", "instrument_type": "micro",
        },
    )
    template = r.json()
    questions = {}
    for qcode, scale, domain in [
        ("digest_nps", "nps", "loyalty"),
        ("digest_comm", "likert5", "communication"),
    ]:
        q = await client.post(
            "/api/feedback/admin/questions",
            headers=_auth(),
            json={
                "code": qcode,
                "text_en": "How was it?",
                "text_hi": "कैसा रहा?",
                "scale_type": scale,
                "domain": domain,
            },
        )
        questions[qcode] = q.json()
        await client.post(
            f"/api/feedback/admin/templates/{template['id']}/questions",
            headers=_auth(),
            json={"question_id": q.json()["id"], "sort_order": len(questions)},
        )
    await client.post(f"/api/feedback/admin/templates/{template['id']}/publish", headers=_auth())
    r = await client.post(
        "/api/feedback/admin/trigger-rules",
        headers=_auth(),
        json={
            "name": "digest rule",
            "event_type": "manual",
            "template_id": template["id"],
            "delay_minutes": 0,
            "frequency_cap_days": 0,
        },
    )
    assert r.status_code == 201

    for nps, likert in [(9, 5), (7, 4), (3, 2)]:
        fired = await client.post(
            "/api/feedback/admin/events",
            headers=_auth(),
            json={
                "event_type": "manual",
                "respondent_type": "patient",
                "patient_id": str(patient.id),
                "doctor_id": str(doctor.id),
            },
        )
        assert fired.status_code == 201, fired.text
        token = fired.json()[0]["token"]
        survey = (await client.get(f"/api/feedback/invitations/{token}")).json()
        answers = [
            {
                "question_id": q["question_id"],
                "score": nps if q["scale_type"] == "nps" else likert,
            }
            for q in survey["questions"]
        ]
        r = await client.post(
            f"/api/feedback/invitations/{token}/responses",
            json={"answers": answers, "consent_policy_version": "1.0"},
        )
        assert r.status_code == 201, r.text

    r = await client.get(
        "/api/feedback/doctor/digest", headers=_auth("doctor", doctor_id=str(doctor.id))
    )
    assert r.status_code == 200, r.text
    digest = r.json()
    assert digest["response_count"] == 3
    assert digest["nps"] == 0  # 1 promoter − 1 detractor of 3
    assert digest["case_mix_caveat"] is True
    comm = next(d for d in digest["domains"] if d["domain"] == "communication")
    assert comm["avg_score"] == pytest.approx(3.67, abs=0.01)
    assert digest["specialty_nps"] is None  # no peers in specialty
