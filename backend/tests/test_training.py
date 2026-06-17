"""HR programme Phase 2 — Training / L&D tests.

Covers the catalogue → session → nominate → complete flow (with computed
expiry), idempotent nomination, the NABH HRM.TRAINING evidence wiring, and the
HR / ESS role gates.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services import nabh_evidence_service
from app.services import training_service as svc


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def org(db: AsyncSession):
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital
    from app.models.user import User, UserRole

    h = Hospital(
        name_en="LND Hospital", name_hi="x", slug=f"lnd-{uuid.uuid4().hex[:8]}",
        city="Kanpur", phone="0512-0", emergency_phone="9228052805",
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
        employee_code=f"LN-{uuid.uuid4().hex[:6]}", user_id=eu.id, full_name="Ravi Nair",
        hospital_id=h.id, employment_type=EmploymentType.full_time, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return SimpleNamespace(emp_id=emp.id, emp_user=eu.id, hr_user=hr.id)


async def test_full_training_flow_sets_expiry(db: AsyncSession, org) -> None:
    course = await svc.create_course(db, SimpleNamespace(
        title="Fire Safety & BLS", category="safety", description=None,
        is_mandatory=True, validity_days=365,
    ), org.hr_user)
    assert course["is_mandatory"] is True

    session = await svc.schedule_session(db, SimpleNamespace(
        course_id=course["id"], scheduled_on=date.today(),
        faculty="Dr Rao", venue="Hall A", capacity=30,
    ), org.hr_user)

    records = await svc.nominate(db, SimpleNamespace(
        session_id=session["id"], employee_ids=[org.emp_id],
    ), org.hr_user)
    assert len(records) == 1
    assert records[0]["status"] == "nominated"

    done = await svc.mark_completion(db, records[0]["id"], SimpleNamespace(
        completed_on=date.today(), score=92.0,
    ), org.hr_user)
    assert done["status"] == "completed"
    # Expiry computed from the course validity window.
    assert done["expires_on"] == date.today() + timedelta(days=365)
    assert done["expired"] is False


async def test_nominate_is_idempotent(db: AsyncSession, org) -> None:
    course = await svc.create_course(db, SimpleNamespace(
        title="POSH", category="compliance", description=None,
        is_mandatory=True, validity_days=None,
    ), org.hr_user)
    session = await svc.schedule_session(db, SimpleNamespace(
        course_id=course["id"], scheduled_on=None, faculty=None, venue=None, capacity=None,
    ), org.hr_user)
    nom = SimpleNamespace(session_id=session["id"], employee_ids=[org.emp_id])
    await svc.nominate(db, nom, org.hr_user)
    await svc.nominate(db, nom, org.hr_user)
    rows = await svc.list_records(db, session_id=session["id"])
    assert len(rows) == 1  # not double-enrolled


async def test_nabh_training_element(db: AsyncSession, org) -> None:
    # No training yet → HRM.TRAINING is a gap.
    pack = await nabh_evidence_service.build_evidence(db, org.emp_id)
    el = {e["code"]: e for e in pack["elements"]}
    assert el["HRM.TRAINING"]["status"] == "gap"

    # A completed, non-expired mandatory course → compliant.
    course = await svc.create_course(db, SimpleNamespace(
        title="Infection Control", category="safety", description=None,
        is_mandatory=True, validity_days=365,
    ), org.hr_user)
    session = await svc.schedule_session(db, SimpleNamespace(
        course_id=course["id"], scheduled_on=None, faculty=None, venue=None, capacity=None,
    ), org.hr_user)
    recs = await svc.nominate(
        db, SimpleNamespace(session_id=session["id"], employee_ids=[org.emp_id]), org.hr_user
    )
    await svc.mark_completion(
        db, recs[0]["id"], SimpleNamespace(completed_on=date.today(), score=None), org.hr_user
    )

    pack2 = await nabh_evidence_service.build_evidence(db, org.emp_id)
    el2 = {e["code"]: e for e in pack2["elements"]}
    assert el2["HRM.TRAINING"]["status"] == "compliant"
    assert el2["HRM.TRAINING"]["metrics"]["mandatory_current"] is True


async def test_expired_mandatory_training_is_attention(db: AsyncSession, org) -> None:
    from app.models.training import TrainingCourse, TrainingRecord, TrainingRecordStatus

    course = TrainingCourse(title="Old BLS", is_mandatory=True, validity_days=365)
    db.add(course)
    await db.flush()
    db.add(TrainingRecord(
        employee_id=org.emp_id, employee_name="Ravi Nair", course_id=course.id,
        course_title=course.title, is_mandatory=True, status=TrainingRecordStatus.completed,
        completed_on=date.today() - timedelta(days=400),
        expires_on=date.today() - timedelta(days=35),
    ))
    await db.flush()
    pack = await nabh_evidence_service.build_evidence(db, org.emp_id)
    el = {e["code"]: e for e in pack["elements"]}
    assert el["HRM.TRAINING"]["status"] == "attention"
    assert el["HRM.TRAINING"]["metrics"]["expired_mandatory"] is True


async def test_role_and_ess_gates(client: httpx.AsyncClient, org) -> None:
    denied = await client.get("/api/hr/training/courses", headers=_auth("patient"))
    assert denied.status_code == 403
    ok = await client.post(
        "/api/hr/training/courses",
        json={"title": "Hand Hygiene", "category": "safety", "is_mandatory": True},
        headers=_auth("hr_manager", org.hr_user),
    )
    assert ok.status_code == 201
    mine = await client.get("/api/employee/me/training", headers=_auth("employee", org.emp_user))
    assert mine.status_code == 200
