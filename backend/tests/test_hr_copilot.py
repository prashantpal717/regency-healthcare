"""HR programme — HR Copilot tests (advisory, read-only AI assistant).

Covers the live context snapshot aggregation, grounded demo-mode answers
(licence / NABH / headcount / recruitment routing), the read-only guarantee
(no audit rows written), and the HR role gate. Runs in demo AI mode so answers
are deterministic.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

import httpx
import pytest
from jose import jwt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit_log import AuditLog
from app.services import hr_copilot_service as svc


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def estate(db: AsyncSession):
    """A hospital with a clinician whose NMC licence expires in 10 days."""
    from app.models.employee import (
        Employee,
        EmployeeLicense,
        EmployeeStatus,
        EmploymentType,
        LicenseStatus,
        LicenseType,
    )
    from app.models.hospital import Hospital

    h = Hospital(
        name_en="Copilot Hospital", name_hi="x", slug=f"co-{uuid.uuid4().hex[:8]}",
        city="Kanpur", phone="0512-0", emergency_phone="8127248127",
        total_beds=30, icu_beds=4, nabh_accredited=True, established_year=2012,
    )
    db.add(h)
    await db.flush()
    # A consultant clinician (→ headcount.clinical) with a licence expiring
    # within the "soon" window.
    emp = Employee(
        employee_code=f"CO-{uuid.uuid4().hex[:6]}", full_name="Dr Meera Nair",
        hospital_id=h.id, employment_type=EmploymentType.consultant, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    db.add(EmployeeLicense(
        employee_id=emp.id, license_type=LicenseType.nmc, status=LicenseStatus.active,
        license_number="NMC-1", expires_on=date.today() + timedelta(days=10),
    ))
    await db.flush()
    return h.id, emp.id


async def test_context_aggregates_estate(db: AsyncSession, estate) -> None:
    hospital_id, _ = estate
    ctx = await svc.build_context(db, hospital_id=hospital_id)
    assert ctx["headcount"]["total_active"] == 1
    assert ctx["headcount"]["clinical"] == 1
    assert ctx["licences"]["expiring_soon"] == 1
    assert ctx["licences"]["examples"][0]["employee"] == "Dr Meera Nair"
    # NABH rollup is wired in (this lone clinician is un-credentialed → a gap).
    assert ctx["nabh_hrm"]["staff_with_gaps"] >= 1


async def test_answer_is_grounded_in_context(db: AsyncSession, estate) -> None:
    hospital_id, _ = estate
    out = await svc.ask(db, question="Which licences are expiring soon?", hospital_id=hospital_id)
    # Demo answer pulls the real expiring count + name from the snapshot.
    assert "1 licence" in out["answer"]
    assert "Dr Meera Nair" in out["answer"]
    assert out["context"]["licences"]["expiring_soon"] == 1


async def test_headcount_question_routes_to_headcount(db: AsyncSession, estate) -> None:
    hospital_id, _ = estate
    out = await svc.ask(db, question="How many staff do we have?", hospital_id=hospital_id)
    assert "1 active staff" in out["answer"] or "headcount is 1" in out["answer"]


async def test_nabh_question_reports_readiness(db: AsyncSession, estate) -> None:
    hospital_id, _ = estate
    out = await svc.ask(
        db, question="What's our NABH compliance readiness?", hospital_id=hospital_id
    )
    assert "readiness" in out["answer"].lower()
    assert "%" in out["answer"]


async def test_empty_question_rejected(db: AsyncSession, estate) -> None:
    hospital_id, _ = estate
    with pytest.raises(ValueError, match="empty"):
        await svc.ask(db, question="   ", hospital_id=hospital_id)


async def test_copilot_is_read_only_no_audit(db: AsyncSession, estate) -> None:
    hospital_id, _ = estate
    before = (await db.execute(select(func.count()).select_from(AuditLog))).scalar()
    await svc.ask(db, question="Give me an overview", hospital_id=hospital_id)
    after = (await db.execute(select(func.count()).select_from(AuditLog))).scalar()
    assert before == after  # advisory copilot writes nothing


async def test_endpoints_require_hr_role(client: httpx.AsyncClient, estate) -> None:
    r = await client.get("/api/hr/copilot/context", headers=_auth("patient"))
    assert r.status_code == 403
    r2 = await client.post(
        "/api/hr/copilot/ask", json={"question": "overview"}, headers=_auth("patient")
    )
    assert r2.status_code == 403
    ok = await client.post(
        "/api/hr/copilot/ask",
        json={"question": "How many staff do we have?"},
        headers=_auth("hr_manager"),
    )
    assert ok.status_code == 200
    assert ok.json()["answer"]
