"""Tests for the milestone-driven discharge workflow (G6, Phase 3).

Covers the state machine end-to-end: initiate → clear nursing/pharmacy/
lab/billing gates (role-gated) → sign the discharge summary (HITL) →
finalize (bed release + gate pass), plus the guard rails: finalize is
blocked while a gate is pending or the summary is unsigned, and each gate
can only be cleared by its owning team.
"""

from __future__ import annotations

import uuid

import pytest
from jose import jwt

from app.config import settings
from app.services import ipd_discharge_service, ipd_service


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    payload = {"sub": str(user_id or uuid.uuid4()), "role": role}
    if role == "doctor":
        # get_current_doctor requires a doctor_id claim; sign/draft don't
        # touch the doctors table, so any UUID satisfies the dependency.
        payload["doctor_id"] = str(uuid.uuid4())
    token = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return {"Authorization": f"Bearer {token}"}


async def _real_user(db, role: str):
    """A real User row so *_by FK columns (initiated_by, *_cleared_by,
    signed_by) stay valid — Postgres enforces the constraint even though
    SQLite doesn't."""
    from app.models.user import User, UserRole

    u = User(
        mobile=None, email=f"{role}-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole(role), is_active=True,
    )
    db.add(u)
    await db.flush()
    return u


@pytest.fixture
async def admitted(db, patient_with_consent, hospital):
    from app.models.ipd import Bed, Ward, WardType

    patient, _user = patient_with_consent
    ward = Ward(
        hospital_id=hospital.id, code="GW3", name_en="General Ward 3", ward_type=WardType.general,
    )
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="B01")
    db.add(bed)
    await db.flush()

    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id, hospital_id=hospital.id,
        admission_diagnosis="Dengue fever",
    )
    return adm


@pytest.mark.asyncio
async def test_full_discharge_workflow_lifecycle(client, db, admitted):
    admission_id = admitted["id"]
    ipd_user = await _real_user(db, "ipd_coordinator")
    ipd_headers = _auth("ipd_coordinator", ipd_user.id)

    initiate_url = f"/api/ipd/admissions/{admission_id}/discharge/initiate"

    # Initiate.
    resp = await client.post(initiate_url, headers=ipd_headers)
    assert resp.status_code == 201, resp.text
    assert resp.json()["state"] == "initiated"

    # Re-initiating is idempotent (same workflow row).
    resp2 = await client.post(initiate_url, headers=ipd_headers)
    assert resp2.json()["id"] == resp.json()["id"]

    # Clear each gate with its owning role.
    for clearance_type, role in [
        ("nursing", "nurse"), ("pharmacy", "pharmacist"),
        ("lab", "lab_technician"), ("billing", "cashier"),
    ]:
        gate_user = await _real_user(db, role)
        r = await client.patch(
            f"/api/ipd/admissions/{admission_id}/discharge/clearance",
            json={"clearance_type": clearance_type},
            headers=_auth(role, gate_user.id),
        )
        assert r.status_code == 200, r.text
        assert r.json()[f"{clearance_type}_status"] == "cleared"

    # Sign the discharge summary (doctor-only, HITL).
    doctor_user = await _real_user(db, "doctor")
    sign = await client.post(
        f"/api/ipd/admissions/{admission_id}/discharge-summary/sign",
        json={"final_text": "Patient recovered well. Discharge in stable condition."},
        headers=_auth("doctor", doctor_user.id),
    )
    assert sign.status_code == 200, sign.text
    assert sign.json()["status"] == "accepted"

    # Workflow should now be "ready" (all cleared + summary signed).
    wf = await client.get(f"/api/ipd/admissions/{admission_id}/discharge", headers=ipd_headers)
    assert wf.json()["state"] == "ready"

    # Finalize — releases the bed and issues a gate pass.
    final = await client.post(
        f"/api/ipd/admissions/{admission_id}/discharge/finalize",
        json={"discharge_type": "routine", "free_bed_to": "vacant"},
        headers=ipd_headers,
    )
    assert final.status_code == 200, final.text
    body = final.json()
    assert body["status"] == "discharged"
    assert body["gate_pass_no"] is not None
    assert body["gate_pass_no"].startswith("GP-")


@pytest.mark.asyncio
async def test_finalize_blocked_without_all_clearances(db, admitted):
    admission_id = admitted["id"]
    await ipd_discharge_service.initiate(db, admission_id)
    await ipd_discharge_service.clear(db, admission_id, clearance_type="nursing", cleared_by=None)
    await ipd_discharge_service.sign_summary(
        db, admission_id, final_text="Draft summary", signed_by=None
    )

    with pytest.raises(ValueError, match="Pending clearances"):
        await ipd_discharge_service.finalize(db, admission_id)


@pytest.mark.asyncio
async def test_finalize_blocked_without_signed_summary(db, admitted):
    admission_id = admitted["id"]
    await ipd_discharge_service.initiate(db, admission_id)
    for c in ("nursing", "pharmacy", "lab", "billing"):
        await ipd_discharge_service.clear(db, admission_id, clearance_type=c, cleared_by=None)

    with pytest.raises(ValueError, match="must be signed"):
        await ipd_discharge_service.finalize(db, admission_id)


@pytest.mark.asyncio
async def test_clearance_rejects_wrong_role(client, db, admitted):
    admission_id = admitted["id"]
    ipd_user = await _real_user(db, "ipd_coordinator")
    await client.post(
        f"/api/ipd/admissions/{admission_id}/discharge/initiate",
        headers=_auth("ipd_coordinator", ipd_user.id),
    )

    # A nurse cannot clear the billing gate.
    resp = await client.patch(
        f"/api/ipd/admissions/{admission_id}/discharge/clearance",
        json={"clearance_type": "billing"},
        headers=_auth("nurse"),
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_signed_summary_is_immutable_to_redraft(db, admitted):
    admission_id = admitted["id"]
    await ipd_discharge_service.sign_summary(
        db, admission_id, final_text="Final signed text", signed_by=None
    )

    with pytest.raises(ValueError, match="already signed"):
        await ipd_discharge_service.draft_summary(db, admission_id, "a new ai draft")


@pytest.mark.asyncio
async def test_discharge_summary_sign_requires_doctor_role(client, admitted):
    admission_id = admitted["id"]
    resp = await client.post(
        f"/api/ipd/admissions/{admission_id}/discharge-summary/sign",
        json={"final_text": "Some summary"},
        headers=_auth("nurse"),
    )
    assert resp.status_code == 403
