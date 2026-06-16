"""HR programme P3.S2 — Clinical rostering & skill-mix safety tests.

Covers staffing-requirement upsert, ward assignment, and the safety
evaluation — including the moat case: a ward-shift is flagged ``unsafe`` when
nobody on duty holds the privilege the requirement demands, and flips to
``safe`` once a credentialed-and-granted clinician is rostered on.
"""
from __future__ import annotations

import uuid
from datetime import date

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def hr_user(db: AsyncSession):
    from app.models.user import User, UserRole

    u = User(mobile=None, email=f"hr-{uuid.uuid4().hex[:6]}@e.com", role=UserRole.hr_manager, is_active=True)
    db.add(u)
    await db.flush()
    return u.id


@pytest.fixture
async def ward(db: AsyncSession):
    """A hospital + ICU department + Morning shift + a 'Staff Nurse' designation.

    Returns (department_id, shift_id, hospital_id, nurse_designation_id)."""
    from app.models.attendance import Shift
    from app.models.employee import Department, Designation
    from app.models.hospital import Hospital
    from datetime import time

    h = Hospital(
        name_en="Roster Hospital", name_hi="x", slug=f"rh-{uuid.uuid4().hex[:8]}",
        city="Kanpur", phone="0512-0", emergency_phone="9228052805",
        total_beds=40, icu_beds=6, nabh_accredited=True, established_year=2009,
    )
    db.add(h)
    await db.flush()
    dept = Department(hospital_id=h.id, name_en="ICU", name_hi="आईसीयू")
    desig = Designation(name_en="Staff Nurse", grade="N2")
    shift = Shift(name_en="Night", code="N", start_time=time(0, 0), end_time=time(8, 0))
    db.add_all([dept, desig, shift])
    await db.flush()
    return dept.id, shift.id, h.id, desig.id


async def _make_nurse(db: AsyncSession, hospital_id, desig_id, name="Nurse Roster"):
    from app.models.employee import Employee, EmployeeStatus, EmploymentType

    emp = Employee(
        employee_code=f"RN-{uuid.uuid4().hex[:6]}", full_name=name, hospital_id=hospital_id,
        designation_id=desig_id, employment_type=EmploymentType.full_time, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return emp.id


async def test_requirement_upsert_and_list(client: httpx.AsyncClient, ward, hr_user) -> None:
    dept_id, shift_id, _, _ = ward
    r = await client.post(
        "/api/hr/rostering/requirements",
        json={"department_id": str(dept_id), "shift_id": str(shift_id), "min_total": 2, "min_nurses": 2},
        headers=_auth("hr_manager", hr_user),
    )
    assert r.status_code == 201, r.text
    # Upsert: same dept+shift updates in place (no duplicate row).
    r2 = await client.post(
        "/api/hr/rostering/requirements",
        json={"department_id": str(dept_id), "shift_id": str(shift_id), "min_total": 3, "min_nurses": 2},
        headers=_auth("hr_manager", hr_user),
    )
    assert r2.status_code == 201
    rl = await client.get(
        f"/api/hr/rostering/requirements?department_id={dept_id}", headers=_auth("hr_manager", hr_user)
    )
    assert rl.status_code == 200
    rows = rl.json()
    assert len(rows) == 1
    assert rows[0]["min_total"] == 3


async def test_safety_understaffed_then_safe(
    client: httpx.AsyncClient, ward, hr_user, db: AsyncSession
) -> None:
    dept_id, shift_id, hospital_id, desig_id = ward
    today = date.today().isoformat()
    # Require 2 nurses on the night shift.
    await client.post(
        "/api/hr/rostering/requirements",
        json={"department_id": str(dept_id), "shift_id": str(shift_id), "min_total": 2, "min_nurses": 2},
        headers=_auth("hr_manager", hr_user),
    )
    # Roster only one nurse → understaffed.
    n1 = await _make_nurse(db, hospital_id, desig_id, "Nurse A")
    await client.post(
        "/api/hr/rostering/assign",
        json={"employee_id": str(n1), "shift_id": str(shift_id), "department_id": str(dept_id), "date": today},
        headers=_auth("hr_manager", hr_user),
    )
    rs = await client.get(
        f"/api/hr/rostering/safety?department_id={dept_id}&date={today}", headers=_auth("hr_manager", hr_user)
    )
    assert rs.status_code == 200, rs.text
    report = rs.json()
    assert report["safe"] is False
    night = next(s for s in report["shifts"] if s["shift_id"] == str(shift_id))
    assert night["status"] == "understaffed"
    assert night["assigned_nurses"] == 1

    # Roster a second nurse → safe.
    n2 = await _make_nurse(db, hospital_id, desig_id, "Nurse B")
    await client.post(
        "/api/hr/rostering/assign",
        json={"employee_id": str(n2), "shift_id": str(shift_id), "department_id": str(dept_id), "date": today},
        headers=_auth("hr_manager", hr_user),
    )
    rs2 = await client.get(
        f"/api/hr/rostering/safety?department_id={dept_id}&date={today}", headers=_auth("hr_manager", hr_user)
    )
    night2 = next(s for s in rs2.json()["shifts"] if s["shift_id"] == str(shift_id))
    assert night2["status"] == "safe"
    assert rs2.json()["safe"] is True


async def test_safety_unsafe_without_required_privilege(
    client: httpx.AsyncClient, ward, hr_user, db: AsyncSession
) -> None:
    """The moat case: a privilege the ward requires is not held by anyone on duty."""
    dept_id, shift_id, hospital_id, desig_id = ward
    today = date.today().isoformat()

    # A privilege the ICU night shift requires.
    rp = await client.post(
        "/api/hr/credentialing/privileges",
        json={"code": f"ADM-ICU-{uuid.uuid4().hex[:3].upper()}", "name_en": "ICU admission", "category": "admission"},
        headers=_auth("hr_manager", hr_user),
    )
    priv_id = rp.json()["id"]
    await client.post(
        "/api/hr/rostering/requirements",
        json={
            "department_id": str(dept_id), "shift_id": str(shift_id),
            "min_total": 1, "min_nurses": 1, "required_privilege_id": priv_id,
        },
        headers=_auth("hr_manager", hr_user),
    )
    # Roster a nurse who does NOT hold the privilege → unsafe.
    nurse = await _make_nurse(db, hospital_id, desig_id, "Uncredentialed Nurse")
    await client.post(
        "/api/hr/rostering/assign",
        json={"employee_id": str(nurse), "shift_id": str(shift_id), "department_id": str(dept_id), "date": today},
        headers=_auth("hr_manager", hr_user),
    )
    rs = await client.get(
        f"/api/hr/rostering/safety?department_id={dept_id}&date={today}", headers=_auth("hr_manager", hr_user)
    )
    night = next(s for s in rs.json()["shifts"] if s["shift_id"] == str(shift_id))
    assert night["status"] == "unsafe"
    assert night["required_privilege_covered"] is False

    # Credential the nurse + grant the privilege → safe.
    ro = await client.post(
        "/api/hr/credentialing/records",
        json={"employee_id": str(nurse)},
        headers=_auth("hr_manager", hr_user),
    )
    await client.post(
        f"/api/hr/credentialing/records/{ro.json()['id']}/decision",
        json={"action": "verify"},
        headers=_auth("hr_manager", hr_user),
    )
    rg = await client.post(
        "/api/hr/credentialing/grants",
        json={"employee_id": str(nurse), "privilege_id": priv_id},
        headers=_auth("hr_manager", hr_user),
    )
    grant_ok = await client.post(
        f"/api/hr/credentialing/grants/{rg.json()['id']}/decision",
        json={"action": "grant"},
        headers=_auth("hr_manager", hr_user),
    )
    assert grant_ok.status_code == 200, grant_ok.text

    rs2 = await client.get(
        f"/api/hr/rostering/safety?department_id={dept_id}&date={today}", headers=_auth("hr_manager", hr_user)
    )
    night2 = next(s for s in rs2.json()["shifts"] if s["shift_id"] == str(shift_id))
    assert night2["status"] == "safe"
    assert night2["required_privilege_covered"] is True


async def test_role_gating(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/hr/rostering/requirements", headers=_auth("nurse"))
    assert r.status_code == 403
