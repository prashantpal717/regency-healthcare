"""HR programme Phase 2 — Performance / PMS tests.

Covers the appraisal flow (open → self-review → AI-summary HITL → manager
review → completed with a weighted overall), the self-review ownership guard,
the NABH HRM appraisal evidence wiring, and the HR role gate. Demo AI mode so
the summary draft is deterministic.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services import nabh_evidence_service
from app.services import performance_service as svc


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def org(db: AsyncSession):
    """Hospital + a User-linked employee + an hr_manager user."""
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital
    from app.models.user import User, UserRole

    h = Hospital(
        name_en="PMS Hospital", name_hi="x", slug=f"pms-{uuid.uuid4().hex[:8]}",
        city="Kanpur", phone="0512-0", emergency_phone="8127248127",
        total_beds=20, icu_beds=2, nabh_accredited=True, established_year=2014,
    )
    db.add(h)
    await db.flush()
    eu = User(
        mobile=None, email=f"e-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.employee, is_active=True,
    )
    hr = User(
        mobile=None, email=f"hr-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.hr_manager, is_active=True,
    )
    db.add_all([eu, hr])
    await db.flush()
    emp = Employee(
        employee_code=f"PM-{uuid.uuid4().hex[:6]}", user_id=eu.id, full_name="Asha Rao",
        hospital_id=h.id, employment_type=EmploymentType.full_time, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return SimpleNamespace(hospital_id=h.id, emp_id=emp.id, emp_user=eu.id, hr_user=hr.id)


async def _open_with_goals(db: AsyncSession, org, actor):
    cycle = await svc.create_cycle(
        db,
        SimpleNamespace(
            name="FY25-26 Annual", period_label="FY25-26", starts_on=None, ends_on=None
        ),
        actor,
    )
    appraisal = await svc.open_appraisal(db, SimpleNamespace(
        cycle_id=cycle["id"], employee_id=org.emp_id, manager_id=None,
        goals=[
            SimpleNamespace(title="Patient safety", description=None, weight=2.0),
            SimpleNamespace(title="Teamwork", description=None, weight=1.0),
        ],
    ), actor)
    return cycle, appraisal


async def test_full_appraisal_flow(db: AsyncSession, org) -> None:
    _, appraisal = await _open_with_goals(db, org, org.hr_user)
    assert appraisal["status"] == "self_review"
    gids = [g["id"] for g in appraisal["goals"]]

    # Employee self review → manager_review.
    after_self = await svc.submit_self_review(db, appraisal["id"], SimpleNamespace(
        self_rating=4.0, self_comments="Good year.",
        goals=[SimpleNamespace(goal_id=gids[0], rating=5.0, comments=None),
               SimpleNamespace(goal_id=gids[1], rating=3.0, comments=None)],
    ), org.emp_user)
    assert after_self["status"] == "manager_review"

    # AI summary draft is staged pending (not applied to manager_comments).
    drafted = await svc.generate_summary(db, appraisal["id"], org.hr_user)
    assert drafted["ai_summary_status"] == "pending"
    assert drafted["ai_summary_draft"]
    assert drafted["manager_comments"] is None

    accepted = await svc.decide_summary(db, appraisal["id"], "accept", org.hr_user)
    assert accepted["ai_summary_status"] == "accepted"
    assert accepted["manager_comments"] == drafted["ai_summary_draft"]

    # Manager review → completed with weighted overall (5*2 + 4*1)/3 = 4.67.
    done = await svc.submit_manager_review(db, appraisal["id"], SimpleNamespace(
        manager_rating=4.5, manager_comments=None,
        goals=[SimpleNamespace(goal_id=gids[0], rating=5.0, comments=None),
               SimpleNamespace(goal_id=gids[1], rating=4.0, comments=None)],
    ), org.hr_user)
    assert done["status"] == "completed"
    assert done["overall_rating"] == 4.67


async def test_self_review_ownership_guard(db: AsyncSession, org) -> None:
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.user import User, UserRole

    _, appraisal = await _open_with_goals(db, org, org.hr_user)
    # A different real employee cannot submit someone else's self review.
    other_u = User(
        mobile=None, email=f"o-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.employee, is_active=True,
    )
    db.add(other_u)
    await db.flush()
    db.add(Employee(
        employee_code=f"OT-{uuid.uuid4().hex[:6]}", user_id=other_u.id, full_name="Other Person",
        hospital_id=org.hospital_id, employment_type=EmploymentType.full_time,
        status=EmployeeStatus.active,
    ))
    await db.flush()
    with pytest.raises(PermissionError):
        await svc.submit_self_review(db, appraisal["id"], SimpleNamespace(
            self_rating=3.0, self_comments=None, goals=[],
        ), other_u.id)


async def test_summary_reject_discards_draft(db: AsyncSession, org) -> None:
    _, appraisal = await _open_with_goals(db, org, org.hr_user)
    gids = [g["id"] for g in appraisal["goals"]]
    await svc.submit_self_review(db, appraisal["id"], SimpleNamespace(
        self_rating=3.0, self_comments=None,
        goals=[SimpleNamespace(goal_id=gids[0], rating=3.0, comments=None)],
    ), org.emp_user)
    await svc.generate_summary(db, appraisal["id"], org.hr_user)
    rejected = await svc.decide_summary(db, appraisal["id"], "reject", org.hr_user)
    assert rejected["ai_summary_status"] == "rejected"
    assert rejected["ai_summary_draft"] is None
    assert rejected["manager_comments"] is None


async def test_nabh_appraisal_element(db: AsyncSession, org) -> None:
    from app.models.performance import (
        Appraisal,
        AppraisalCycle,
        AppraisalCycleStatus,
        AppraisalStatus,
    )

    # No appraisal yet → HRM.APPRAISAL is a gap.
    pack = await nabh_evidence_service.build_evidence(db, org.emp_id)
    el = {e["code"]: e for e in pack["elements"]}
    assert el["HRM.APPRAISAL"]["status"] == "gap"

    # A recent completed appraisal → compliant.
    cycle = AppraisalCycle(name="C", status=AppraisalCycleStatus.active)
    db.add(cycle)
    await db.flush()
    db.add(Appraisal(
        cycle_id=cycle.id, employee_id=org.emp_id, employee_name="Asha Rao",
        status=AppraisalStatus.completed, overall_rating=4.2,
        finalized_at=datetime.now(timezone.utc) - timedelta(days=30),
    ))
    await db.flush()
    pack2 = await nabh_evidence_service.build_evidence(db, org.emp_id)
    el2 = {e["code"]: e for e in pack2["elements"]}
    assert el2["HRM.APPRAISAL"]["status"] == "compliant"
    assert el2["HRM.APPRAISAL"]["metrics"]["latest_overall"] == 4.2


async def test_role_and_ess_gates(client: httpx.AsyncClient, org) -> None:
    # HR management gate.
    denied = await client.get("/api/hr/performance/cycles", headers=_auth("patient"))
    assert denied.status_code == 403
    ok = await client.post(
        "/api/hr/performance/cycles", json={"name": "FY25-26"},
        headers=_auth("hr_manager", org.hr_user),
    )
    assert ok.status_code == 201
    # ESS gate: the signed-in employee can list their own appraisals.
    mine = await client.get("/api/employee/me/appraisals", headers=_auth("employee", org.emp_user))
    assert mine.status_code == 200
