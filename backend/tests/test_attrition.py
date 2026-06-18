"""HR programme Phase 2 — Attrition prediction tests.

Covers the deterministic scoring/banding, the scan flagging high-risk staff
(pulling appraisal + loan + training signals), the AI retention-action HITL gate
(acknowledge adopts the draft, dismiss discards it), and the HR role gate.
Demo AI mode so the briefing/action drafts are deterministic.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services import attrition_service as svc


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
        name_en="Attr Hospital", name_hi="x", slug=f"attr-{uuid.uuid4().hex[:8]}",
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
    emp = Employee(
        employee_code=f"AT-{uuid.uuid4().hex[:6]}", full_name="Neha Gupta",
        hospital_id=h.id, employment_type=EmploymentType.full_time, status=EmployeeStatus.active,
        date_of_joining=date.today() - timedelta(days=200),  # early tenure (<1y)
    )
    db.add(emp)
    await db.flush()
    return SimpleNamespace(hospital_id=h.id, emp_id=emp.id, hr_user=hr.id)


def test_scoring_bands() -> None:
    # Low rating (40) + loan (20) + no training (10) + early tenure (15) = 85 → high.
    score, factors = svc.score_employee(
        rating=2.0, loan_outstanding=500000, has_current_mandatory_training=False, tenure_days=200,
    )
    assert score == 85
    assert svc._band(score) == svc.RiskBand.high
    assert any("Low recent appraisal" in f for f in factors)

    # Clean profile → low band, not flagged.
    clean, _ = svc.score_employee(
        rating=4.5, loan_outstanding=0, has_current_mandatory_training=True, tenure_days=900,
    )
    assert clean == 0
    assert svc._band(clean) == svc.RiskBand.low


async def _add_completed_appraisal(db: AsyncSession, emp_id, rating: float) -> None:
    from app.models.performance import (
        Appraisal,
        AppraisalCycle,
        AppraisalCycleStatus,
        AppraisalStatus,
    )

    cycle = AppraisalCycle(name="C", status=AppraisalCycleStatus.active)
    db.add(cycle)
    await db.flush()
    db.add(Appraisal(
        cycle_id=cycle.id, employee_id=emp_id, employee_name="Neha Gupta",
        status=AppraisalStatus.completed, overall_rating=rating,
        finalized_at=datetime.now(timezone.utc) - timedelta(days=10),
    ))
    await db.flush()


async def test_scan_flags_high_risk(db: AsyncSession, org) -> None:
    from app.models.loan import EmployeeLoan, LoanStatus

    await _add_completed_appraisal(db, org.emp_id, 2.0)  # low rating
    db.add(EmployeeLoan(
        employee_id=org.emp_id, employee_name="Neha Gupta", loan_type="salary_advance",
        principal_paise=500000, tenure_months=6, emi_paise=0, total_payable_paise=500000,
        outstanding_paise=500000, status=LoanStatus.active,
    ))
    await db.flush()

    result = await svc.scan(db, org.hr_user, hospital_id=org.hospital_id)
    assert result["scanned"] == 1
    assert result["flagged"] == 1
    assert result["by_band"]["high"] == 1
    assert result["briefing"]  # advisory LLM briefing (demo)
    risk = result["risks"][0]
    assert risk["band"] == "high"
    assert risk["status"] == "open"
    assert risk["ai_action_status"] == "none"


async def test_action_hitl_acknowledge_adopts_draft(db: AsyncSession, org) -> None:
    await _add_completed_appraisal(db, org.emp_id, 2.0)
    result = await svc.scan(db, org.hr_user, hospital_id=org.hospital_id)
    risk_id = uuid.UUID(str(result["risks"][0]["id"]))

    drafted = await svc.generate_action(db, risk_id, org.hr_user)
    assert drafted["ai_action_status"] == "pending"
    assert drafted["recommended_action"]

    acked = await svc.decide(db, risk_id, "acknowledge", "Will run 1:1", org.hr_user)
    assert acked["status"] == "acknowledged"
    assert acked["ai_action_status"] == "accepted"  # HITL: draft adopted on acknowledge
    assert acked["recommended_action"] == drafted["recommended_action"]


async def test_action_hitl_dismiss_discards_draft(db: AsyncSession, org) -> None:
    await _add_completed_appraisal(db, org.emp_id, 2.0)
    result = await svc.scan(db, org.hr_user, hospital_id=org.hospital_id)
    risk_id = uuid.UUID(str(result["risks"][0]["id"]))

    await svc.generate_action(db, risk_id, org.hr_user)
    dismissed = await svc.decide(db, risk_id, "dismiss", "Already resigned elsewhere", org.hr_user)
    assert dismissed["status"] == "dismissed"
    assert dismissed["ai_action_status"] == "rejected"
    assert dismissed["recommended_action"] is None


async def test_role_gate(client: httpx.AsyncClient, org) -> None:
    denied = await client.post("/api/hr/attrition/scan", json={}, headers=_auth("patient"))
    assert denied.status_code == 403
    ok = await client.post(
        "/api/hr/attrition/scan",
        json={"hospital_id": str(org.hospital_id)},
        headers=_auth("hr_manager", org.hr_user),
    )
    assert ok.status_code == 200
