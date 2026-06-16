"""HR programme P3.S1 — Credentialing & Privileging tests.

Covers the catalogue, the credentialing verify/reject workflow, the privilege
request → grant HITL gate (including the "no verified credentialing" block),
revoke, ESS reads, and role gating. Staff JWTs are minted directly; HR
mutations use a *real* ``hr_manager`` user because ``reviewed_by`` /
``decided_by`` / ``requested_by`` carry FKs to ``users.id``.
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
    """A real hr_manager User — required because credentialing rows carry FKs
    to users.id (a random JWT sub would violate them)."""
    from app.models.user import User, UserRole

    u = User(mobile=None, email=f"hr-{uuid.uuid4().hex[:6]}@e.com", role=UserRole.hr_manager, is_active=True)
    db.add(u)
    await db.flush()
    return u.id


@pytest.fixture
async def linked_employee(db: AsyncSession):
    """A hospital + a User-linked Employee → (user_id, employee_id, hospital_id)."""
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital
    from app.models.user import User, UserRole

    h = Hospital(
        name_en="P3 Hospital", name_hi="x", slug=f"p3-{uuid.uuid4().hex[:8]}",
        city="Lucknow", phone="0522-0", emergency_phone="9228052805",
        total_beds=30, icu_beds=4, nabh_accredited=True, established_year=2010,
    )
    db.add(h)
    await db.flush()
    u = User(mobile=None, email=f"{uuid.uuid4().hex[:6]}@e.com", role=UserRole.employee, is_active=True)
    db.add(u)
    await db.flush()
    emp = Employee(
        employee_code=f"P3-{uuid.uuid4().hex[:6]}", user_id=u.id, full_name="Dr P3 Consultant",
        hospital_id=h.id, employment_type=EmploymentType.consultant, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return u.id, emp.id, h.id


async def _make_privilege(client: httpx.AsyncClient, hr_user) -> str:
    r = await client.post(
        "/api/hr/credentialing/privileges",
        json={
            "code": f"SURG-{uuid.uuid4().hex[:4].upper()}",
            "name_en": "Perform appendectomy",
            "name_hi": "अपेंडेक्टॉमी करें",
            "category": "surgical",
        },
        headers=_auth("hr_manager", hr_user),
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_privilege_catalogue_create_and_duplicate(
    client: httpx.AsyncClient, hr_user
) -> None:
    code = f"PROC-{uuid.uuid4().hex[:4].upper()}"
    r = await client.post(
        "/api/hr/credentialing/privileges",
        json={"code": code, "name_en": "Central line insertion", "category": "procedural"},
        headers=_auth("hr_manager", hr_user),
    )
    assert r.status_code == 201
    # Codes are normalised to upper-case and must be unique.
    r2 = await client.post(
        "/api/hr/credentialing/privileges",
        json={"code": code.lower(), "name_en": "dup", "category": "procedural"},
        headers=_auth("hr_manager", hr_user),
    )
    assert r2.status_code == 400

    rl = await client.get("/api/hr/credentialing/privileges", headers=_auth("hr_manager", hr_user))
    assert rl.status_code == 200
    assert any(p["code"] == code for p in rl.json())


async def test_invalid_category_rejected(client: httpx.AsyncClient, hr_user) -> None:
    r = await client.post(
        "/api/hr/credentialing/privileges",
        json={"code": f"X-{uuid.uuid4().hex[:4]}", "name_en": "bad", "category": "bogus"},
        headers=_auth("hr_manager", hr_user),
    )
    assert r.status_code == 400


async def test_credentialing_verify_then_grant(
    client: httpx.AsyncClient, linked_employee, hr_user
) -> None:
    user_id, emp_id, _ = linked_employee
    priv_id = await _make_privilege(client, hr_user)

    # 1. Requesting a grant BEFORE credentialing must be blocked at decision.
    rg = await client.post(
        "/api/hr/credentialing/grants",
        json={"employee_id": str(emp_id), "privilege_id": priv_id},
        headers=_auth("hr_manager", hr_user),
    )
    assert rg.status_code == 201
    grant_id = rg.json()["id"]
    assert rg.json()["status"] == "requested"

    blocked = await client.post(
        f"/api/hr/credentialing/grants/{grant_id}/decision",
        json={"action": "grant"},
        headers=_auth("hr_manager", hr_user),
    )
    assert blocked.status_code == 400  # no verified credentialing yet

    # 2. Open + verify the credentialing dossier (HITL).
    ro = await client.post(
        "/api/hr/credentialing/records",
        json={"employee_id": str(emp_id), "verified_qualifications": ["MBBS", "MS"]},
        headers=_auth("hr_manager", hr_user),
    )
    assert ro.status_code == 201
    rec_id = ro.json()["id"]
    assert ro.json()["status"] == "under_review"

    rv = await client.post(
        f"/api/hr/credentialing/records/{rec_id}/decision",
        json={"action": "verify", "primary_source_verified": True, "valid_for_months": 24},
        headers=_auth("hr_manager", hr_user),
    )
    assert rv.status_code == 200
    assert rv.json()["status"] == "verified"
    assert rv.json()["valid_until"] is not None
    assert rv.json()["days_to_expiry"] > 0

    # 3. Now the grant succeeds and gets an expiry.
    ok = await client.post(
        f"/api/hr/credentialing/grants/{grant_id}/decision",
        json={"action": "grant", "valid_for_months": 12},
        headers=_auth("hr_manager", hr_user),
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "granted"
    assert ok.json()["granted_on"] == date.today().isoformat()
    assert ok.json()["expires_on"] is not None

    # 4. Revoke it.
    rr = await client.post(
        f"/api/hr/credentialing/grants/{grant_id}/decision",
        json={"action": "revoke", "notes": "competency lapse"},
        headers=_auth("hr_manager", hr_user),
    )
    assert rr.status_code == 200
    assert rr.json()["status"] == "revoked"


async def test_credentialing_reject(client: httpx.AsyncClient, linked_employee, hr_user) -> None:
    _, emp_id, _ = linked_employee
    ro = await client.post(
        "/api/hr/credentialing/records",
        json={"employee_id": str(emp_id)},
        headers=_auth("hr_manager", hr_user),
    )
    rec_id = ro.json()["id"]
    rj = await client.post(
        f"/api/hr/credentialing/records/{rec_id}/decision",
        json={"action": "reject", "notes": "registration unverifiable"},
        headers=_auth("hr_manager", hr_user),
    )
    assert rj.status_code == 200
    assert rj.json()["status"] == "rejected"
    # A decided record cannot be decided again.
    again = await client.post(
        f"/api/hr/credentialing/records/{rec_id}/decision",
        json={"action": "verify"},
        headers=_auth("hr_manager", hr_user),
    )
    assert again.status_code == 400


async def test_ess_reads_own_privileges(
    client: httpx.AsyncClient, linked_employee, hr_user
) -> None:
    user_id, emp_id, _ = linked_employee
    priv_id = await _make_privilege(client, hr_user)
    await client.post(
        "/api/hr/credentialing/grants",
        json={"employee_id": str(emp_id), "privilege_id": priv_id},
        headers=_auth("hr_manager", hr_user),
    )

    rp = await client.get("/api/employee/me/privileges", headers=_auth("employee", user_id))
    assert rp.status_code == 200
    assert len(rp.json()) == 1
    assert rp.json()[0]["privilege_id"] == priv_id

    rc = await client.get("/api/employee/me/credentialing", headers=_auth("employee", user_id))
    assert rc.status_code == 200
    assert rc.json() is None  # no dossier opened yet


async def test_role_gating(client: httpx.AsyncClient) -> None:
    # A nurse cannot reach the credentialing admin surface.
    r = await client.get("/api/hr/credentialing/records", headers=_auth("nurse"))
    assert r.status_code == 403
    # A patient cannot reach ESS privileges.
    r = await client.get("/api/employee/me/privileges", headers=_auth("patient"))
    assert r.status_code == 403
