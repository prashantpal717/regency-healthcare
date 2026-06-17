"""HR programme Phase 2 — Onboarding tests.

Covers the case → checklist → submit → verify → complete flow (which creates an
employee), the verification approval gate, the completion guard (required tasks
must be verified), and the HR role gate.
"""
from __future__ import annotations

import uuid
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.employee import Employee
from app.services import onboarding_service as svc


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def org(db: AsyncSession):
    from app.models.hospital import Hospital
    from app.models.user import User, UserRole

    h = Hospital(
        name_en="Onb Hospital", name_hi="x", slug=f"onb-{uuid.uuid4().hex[:8]}",
        city="Kanpur", phone="0512-0", emergency_phone="9228052805",
        total_beds=20, icu_beds=2, nabh_accredited=True, established_year=2014,
    )
    db.add(h)
    await db.flush()
    hr = User(
        mobile=None, email=f"hr-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.hr_manager, is_active=True,
    )
    db.add(hr)
    await db.flush()
    return SimpleNamespace(hospital_id=h.id, hr_user=hr.id)


def _case_payload(org, **over):
    base = {
        "full_name": "Meera Joshi", "email": "meera@example.com", "phone": "9000000000",
        "designation_title": "Staff Nurse", "department_id": None, "hospital_id": org.hospital_id,
        "join_date": date.today(), "employment_type": "full_time", "source_application_id": None,
        "seed_checklist": True,
    }
    base.update(over)
    return SimpleNamespace(**base)


async def _verify_all_required(db, case_id, hr_user):
    """Submit + verify every required task in a case."""
    case = await svc.get_case(db, case_id)
    for t in case["tasks"]:
        if not t["is_required"]:
            continue
        await svc.submit_task(db, t["id"], SimpleNamespace(document_name="file.pdf"), hr_user)
        await svc.verify_task(db, t["id"], "verify", None, hr_user)


async def test_create_seeds_checklist(db: AsyncSession, org) -> None:
    case = await svc.create_case(db, _case_payload(org), org.hr_user)
    assert case["status"] == "invited"
    assert len(case["tasks"]) == len(svc.DEFAULT_CHECKLIST)
    # 8 of the 9 default tasks are required.
    assert case["progress"]["required_total"] == 8
    assert case["progress"]["ready_to_complete"] is False


async def test_full_flow_creates_employee(db: AsyncSession, org) -> None:
    case = await svc.create_case(db, _case_payload(org), org.hr_user)
    first = case["tasks"][0]

    submitted = await svc.submit_task(
        db, first["id"], SimpleNamespace(document_name="aadhaar.pdf"), org.hr_user
    )
    assert submitted["status"] == "submitted"
    assert submitted["document_name"] == "aadhaar.pdf"

    # First activity moves the case to in_progress.
    assert (await svc.get_case(db, case["id"]))["status"] == "in_progress"

    await svc.verify_task(db, first["id"], "verify", None, org.hr_user)
    await _verify_all_required(db, case["id"], org.hr_user)

    done = await svc.complete_case(db, case["id"], org.hr_user)
    assert done["status"] == "completed"
    assert done["employee_id"] is not None

    emp = (await db.execute(
        select(Employee).where(Employee.id == done["employee_id"])
    )).scalar_one()
    assert emp.full_name == "Meera Joshi"
    assert emp.personal_email == "meera@example.com"


async def test_complete_blocked_until_required_verified(db: AsyncSession, org) -> None:
    case = await svc.create_case(db, _case_payload(org), org.hr_user)
    with pytest.raises(ValueError, match="required tasks must be verified"):
        await svc.complete_case(db, case["id"], org.hr_user)


async def test_reject_keeps_task_open(db: AsyncSession, org) -> None:
    case = await svc.create_case(db, _case_payload(org), org.hr_user)
    t = case["tasks"][0]
    await svc.submit_task(db, t["id"], SimpleNamespace(document_name="blurry.jpg"), org.hr_user)
    rejected = await svc.verify_task(db, t["id"], "reject", "Illegible scan", org.hr_user)
    assert rejected["status"] == "rejected"
    assert rejected["review_note"] == "Illegible scan"
    # Verifying a non-submitted task is rejected.
    with pytest.raises(ValueError, match="not awaiting verification"):
        await svc.verify_task(db, t["id"], "verify", None, org.hr_user)


async def test_role_gate(client: httpx.AsyncClient, org) -> None:
    denied = await client.get("/api/hr/onboarding/cases", headers=_auth("patient"))
    assert denied.status_code == 403
    ok = await client.post(
        "/api/hr/onboarding/cases",
        json={"full_name": "Test Hire", "hospital_id": str(org.hospital_id)},
        headers=_auth("hr_manager", org.hr_user),
    )
    assert ok.status_code == 201
