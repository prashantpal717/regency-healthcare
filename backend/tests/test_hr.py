"""HR programme S1 — Employee Master tests.

Covers HR employee CRUD + org structure, role gating, PII masking, and the
ESS profile/dashboard. Staff JWTs are minted directly (no OTP flow for
staff). Each test makes its own uniquely-slugged hospital so committed
service writes don't collide across tests.
"""
from __future__ import annotations

import uuid

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings


def _token(role: str, user_id: uuid.UUID | None = None) -> str:
    payload = {"sub": str(user_id or uuid.uuid4()), "role": role}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(role, user_id)}"}


@pytest.fixture
async def hr_hospital(db: AsyncSession):
    from app.models.hospital import Hospital

    h = Hospital(
        name_en="HR Test Hospital",
        name_hi="एचआर परीक्षण",
        slug=f"hr-test-{uuid.uuid4().hex[:8]}",
        city="Lucknow",
        phone="0522-0000000",
        emergency_phone="9228052805",
        total_beds=50,
        icu_beds=5,
        nabh_accredited=True,
        established_year=2010,
    )
    db.add(h)
    await db.flush()
    return h


async def test_ping_requires_hr_role(client: httpx.AsyncClient) -> None:
    # Non-HR staff (nurse) is rejected.
    r = await client.get("/api/hr/ping", headers=_auth("nurse"))
    assert r.status_code == 403
    # HR manager is allowed.
    r = await client.get("/api/hr/ping", headers=_auth("hr_manager"))
    assert r.status_code == 200
    assert r.json()["role"] == "hr_manager"


async def test_create_and_get_employee_masks_pii(
    client: httpx.AsyncClient, hr_hospital
) -> None:
    payload = {
        "full_name": "Dr. Test Consultant",
        "hospital_id": str(hr_hospital.id),
        "employment_type": "consultant",
        "status": "active",
        "pan": "ABCDE1234F",
        "aadhaar": "1234 5678 9012",
        "bank_account": "000111222333",
        "bank_ifsc": "HDFC0001234",
    }
    r = await client.post("/api/hr/employees", json=payload, headers=_auth("hr_manager"))
    assert r.status_code == 201, r.text
    body = r.json()
    emp_id = body["id"]
    assert body["employee_code"].startswith("REG-")
    # PII is masked, never returned in full.
    assert body["pan_masked"] == "XXXXXX234F"
    assert body["aadhaar_masked"] == "XXXX-XXXX-9012"
    assert body["bank_account_masked"] == "XXXX2333"
    assert "pan" not in body or body.get("pan") is None
    assert "aadhaar" not in body

    # Fetch it back.
    r = await client.get(f"/api/hr/employees/{emp_id}", headers=_auth("hr_manager"))
    assert r.status_code == 200
    assert r.json()["full_name"] == "Dr. Test Consultant"


async def test_create_employee_validates_enums(
    client: httpx.AsyncClient, hr_hospital
) -> None:
    r = await client.post(
        "/api/hr/employees",
        json={
            "full_name": "Bad Type",
            "hospital_id": str(hr_hospital.id),
            "employment_type": "not_a_type",
        },
        headers=_auth("hr_manager"),
    )
    assert r.status_code == 400


async def test_list_and_filter_employees(client: httpx.AsyncClient, hr_hospital) -> None:
    for name in ("Alpha Person", "Beta Person"):
        r = await client.post(
            "/api/hr/employees",
            json={
                "full_name": name,
                "hospital_id": str(hr_hospital.id),
                "employment_type": "full_time",
            },
            headers=_auth("hr_manager"),
        )
        assert r.status_code == 201

    r = await client.get(
        f"/api/hr/employees?hospital_id={hr_hospital.id}", headers=_auth("hr_manager")
    )
    assert r.status_code == 200
    body = r.json()
    assert body["total"] >= 2
    assert {e["full_name"] for e in body["items"]} >= {"Alpha Person", "Beta Person"}

    # Search filter.
    r = await client.get(
        f"/api/hr/employees?hospital_id={hr_hospital.id}&q=Alpha", headers=_auth("hr_manager")
    )
    assert r.status_code == 200
    names = {e["full_name"] for e in r.json()["items"]}
    assert "Alpha Person" in names
    assert "Beta Person" not in names


async def test_update_employee(client: httpx.AsyncClient, hr_hospital) -> None:
    r = await client.post(
        "/api/hr/employees",
        json={
            "full_name": "Mutable Person",
            "hospital_id": str(hr_hospital.id),
            "employment_type": "full_time",
        },
        headers=_auth("hr_manager"),
    )
    emp_id = r.json()["id"]
    r = await client.patch(
        f"/api/hr/employees/{emp_id}",
        json={"status": "suspended", "blood_group": "O+"},
        headers=_auth("hr_manager"),
    )
    assert r.status_code == 200
    assert r.json()["status"] == "suspended"
    assert r.json()["blood_group"] == "O+"


async def test_get_employee_404(client: httpx.AsyncClient) -> None:
    r = await client.get(
        f"/api/hr/employees/{uuid.uuid4()}", headers=_auth("admin")
    )
    assert r.status_code == 404


async def test_departments_and_designations(client: httpx.AsyncClient, hr_hospital) -> None:
    r = await client.post(
        "/api/hr/departments",
        json={"hospital_id": str(hr_hospital.id), "name_en": "Cardiology Dept", "name_hi": "हृदय"},
        headers=_auth("hr_manager"),
    )
    assert r.status_code == 201
    r = await client.get(
        f"/api/hr/departments?hospital_id={hr_hospital.id}", headers=_auth("hr_manager")
    )
    assert r.status_code == 200
    assert any(d["name_en"] == "Cardiology Dept" for d in r.json())

    r = await client.post(
        "/api/hr/designations",
        json={"name_en": "Staff Nurse S1", "grade": "N2"},
        headers=_auth("hr_manager"),
    )
    assert r.status_code == 201
    r = await client.get("/api/hr/designations", headers=_auth("hr_manager"))
    assert r.status_code == 200
    assert any(d["name_en"] == "Staff Nurse S1" for d in r.json())


# ── ESS ───────────────────────────────────────────────────────────────
async def test_ess_dashboard_no_linked_employee(client: httpx.AsyncClient) -> None:
    # An admin previewing ESS has no employee row → graceful zero-count.
    r = await client.get("/api/employee/me/dashboard", headers=_auth("admin"))
    assert r.status_code == 200
    body = r.json()
    assert body["licenses_total"] == 0
    assert any(m["key"] == "profile" for m in body["modules"])


async def test_ess_profile_requires_linked_employee(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/employee/me/profile", headers=_auth("employee"))
    assert r.status_code == 404


async def test_ess_profile_after_link(
    client: httpx.AsyncClient, hr_hospital, db: AsyncSession
) -> None:
    from app.models.user import User, UserRole

    user = User(mobile=None, email="ess.link@example.com", role=UserRole.employee, is_active=True)
    db.add(user)
    await db.flush()

    # HR onboards an employee linked to that user, with a licence.
    r = await client.post(
        "/api/hr/employees",
        json={
            "full_name": "Linked Nurse",
            "hospital_id": str(hr_hospital.id),
            "employment_type": "full_time",
            "user_id": str(user.id),
        },
        headers=_auth("hr_manager"),
    )
    assert r.status_code == 201

    # The linked user can now read their own profile.
    r = await client.get("/api/employee/me/profile", headers=_auth("employee", user.id))
    assert r.status_code == 200
    assert r.json()["full_name"] == "Linked Nurse"
