"""HR programme — Recruitment / ATS tests (AI resume parsing, HITL-gated).

Covers the requisition + candidate CRUD, the AI parse staging a *pending*
draft (NOT applied to the trusted record), the accept/reject HITL gate, the
deterministic demo extraction (skills pulled from the resume text), the audit
trail, and the HR role gate.

Runs in demo AI mode (no ANTHROPIC_API_KEY) so the parser is deterministic.
"""
from __future__ import annotations

import uuid

import httpx
import pytest
from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit_log import AuditLog
from app.services import recruitment_service as svc

_RESUME = """Anita Verma
anita.verma@example.com
+91 9876543210

Staff Nurse with 6 years of experience in ICU and emergency care.
Skills: BLS, ACLS, triage, ventilator management, infection control.
Qualifications: BSc Nursing, GNM. NABH-trained.
"""


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def hr_user(db: AsyncSession):
    """A real hr_manager User — recruitment rows carry FKs to users.id."""
    from app.models.user import User, UserRole

    u = User(
        mobile=None, email=f"hr-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.hr_manager, is_active=True,
    )
    db.add(u)
    await db.flush()
    return u.id


@pytest.fixture
async def hospital(db: AsyncSession):
    from app.models.hospital import Hospital

    h = Hospital(
        name_en="ATS Hospital", name_hi="x", slug=f"ats-{uuid.uuid4().hex[:8]}",
        city="Kanpur", phone="0512-0", emergency_phone="8127248127",
        total_beds=30, icu_beds=4, nabh_accredited=True, established_year=2011,
    )
    db.add(h)
    await db.flush()
    return h.id


async def _make_candidate(db: AsyncSession, hospital_id, actor_id, *, resume: str | None = _RESUME):
    from types import SimpleNamespace

    req = await svc.create_requisition(
        db,
        SimpleNamespace(
            hospital_id=hospital_id, department_id=None, designation_id=None,
            title="Staff Nurse — ICU", description=None, employment_type="full_time", openings=2,
        ),
        actor_id,
    )
    cand = await svc.create_candidate(
        db,
        SimpleNamespace(
            requisition_id=req["id"], full_name="Anita Verma",
            email=None, phone=None, source="portal", resume_text=resume,
        ),
        actor_id,
    )
    return req, cand


async def test_parse_stages_pending_draft_not_applied(db: AsyncSession, hospital, hr_user) -> None:
    _, cand = await _make_candidate(db, hospital, hr_user)
    out = await svc.parse_resume(db, cand["id"], hr_user)

    # AI output is staged as a pending draft …
    assert out["ai_draft_status"] == "pending"
    assert out["ai_draft"] is not None
    # … and NOT applied to the trusted record (root rule #2).
    assert out["parsed_data"] is None
    # Demo extraction reflects the actual resume text.
    assert "ICU" in out["ai_draft"]["skills"]
    assert "BSc Nursing" in out["ai_draft"]["qualifications"]
    assert out["ai_draft"]["email"] == "anita.verma@example.com"
    assert out["ai_draft"]["experience_years"] == 6.0


async def test_accept_applies_draft_and_backfills_contact(
    db: AsyncSession, hospital, hr_user
) -> None:
    _, cand = await _make_candidate(db, hospital, hr_user)
    await svc.parse_resume(db, cand["id"], hr_user)
    out = await svc.decide_parse(db, cand["id"], "accept", hr_user)

    assert out["ai_draft_status"] == "accepted"
    assert out["parsed_data"] is not None
    assert "ICU" in out["parsed_data"]["skills"]
    # Blank contact fields are backfilled from the accepted draft.
    assert out["email"] == "anita.verma@example.com"
    assert out["phone"] == "+91 9876543210"


async def test_reject_discards_draft(db: AsyncSession, hospital, hr_user) -> None:
    _, cand = await _make_candidate(db, hospital, hr_user)
    await svc.parse_resume(db, cand["id"], hr_user)
    out = await svc.decide_parse(db, cand["id"], "reject", hr_user)

    assert out["ai_draft_status"] == "rejected"
    assert out["ai_draft"] is None
    assert out["parsed_data"] is None


async def test_decide_requires_pending_draft(db: AsyncSession, hospital, hr_user) -> None:
    _, cand = await _make_candidate(db, hospital, hr_user)
    with pytest.raises(ValueError, match="pending"):
        await svc.decide_parse(db, cand["id"], "accept", hr_user)


async def test_parse_requires_resume_text(db: AsyncSession, hospital, hr_user) -> None:
    _, cand = await _make_candidate(db, hospital, hr_user, resume=None)
    with pytest.raises(ValueError, match="resume"):
        await svc.parse_resume(db, cand["id"], hr_user)


async def test_parse_and_decision_are_audited(db: AsyncSession, hospital, hr_user) -> None:
    _, cand = await _make_candidate(db, hospital, hr_user)
    await svc.parse_resume(db, cand["id"], hr_user)
    await svc.decide_parse(db, cand["id"], "accept", hr_user)
    actions = {
        a.action
        for a in (
            await db.execute(select(AuditLog).where(AuditLog.resource_id == cand["id"]))
        ).scalars().all()
    }
    assert {"candidate.create", "candidate.parse", "candidate.parse.accept"} <= actions


async def test_endpoints_require_hr_role(
    client: httpx.AsyncClient, db: AsyncSession, hospital
) -> None:
    # Patient role rejected by the HR gate.
    r = await client.get("/api/hr/recruitment/requisitions", headers=_auth("patient"))
    assert r.status_code == 403
    # HR manager can create + list a requisition end-to-end over HTTP.
    ok = await client.post(
        "/api/hr/recruitment/requisitions",
        json={"hospital_id": str(hospital), "title": "Resident — Medicine", "openings": 1},
        headers=_auth("hr_manager"),
    )
    assert ok.status_code == 201
    lst = await client.get("/api/hr/recruitment/requisitions", headers=_auth("hr_manager"))
    assert lst.status_code == 200
    assert any(r["title"] == "Resident — Medicine" for r in lst.json())
