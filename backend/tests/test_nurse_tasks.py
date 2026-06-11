"""Integration tests for nurse-portal Phase 2 — tasks & shift handover.

Covers: task creation + state machine (pending → in_progress → completed),
illegal-transition guard, dashboard task aggregation, SBAR handover
draft→submit→acknowledge lifecycle, and the HITL AI draft (deterministic
fallback grounded in real census data).
"""

from __future__ import annotations

import pytest

from app.models.ipd import Bed, BedStatus, Ward, WardType
from app.services import ipd_service, nurse_service, nurse_task_service


@pytest.fixture
async def admitted(db, patient_with_consent, hospital, doctor):
    ward = Ward(
        hospital_id=hospital.id, code="GW1", name_en="General Ward 1",
        ward_type=WardType.general,
    )
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="GW1-01", status=BedStatus.vacant)
    db.add(bed)
    await db.flush()
    patient, _user = patient_with_consent
    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id,
        attending_doctor_id=doctor.id, hospital_id=hospital.id,
        admission_diagnosis="Pneumonia",
    )
    return adm, hospital, ward


@pytest.mark.asyncio
async def test_task_lifecycle_and_dashboard(db, admitted):
    adm, hospital, _ward = admitted
    from uuid import UUID

    task = await nurse_task_service.create_task(
        db, admission_id=adm["id"], description="Administer IV antibiotics",
        task_type="medication", priority="high",
    )
    assert task["status"] == "pending"
    assert task["patient_name"] == "Test Patient"
    assert task["bed"] == "GW1-01"

    started = await nurse_task_service.update_task_status(db, UUID(task["id"]), "in_progress")
    assert started["status"] == "in_progress"

    # Dashboard reflects the open task.
    dash = await nurse_service.get_dashboard(db, hospital_id=hospital.id)
    assert dash["tasks_pending"] == 1
    assert dash["tasks"][0]["description"] == "Administer IV antibiotics"

    done = await nurse_task_service.update_task_status(db, UUID(task["id"]), "completed")
    assert done["status"] == "completed"
    assert done["completed_at"] is not None

    dash2 = await nurse_service.get_dashboard(db, hospital_id=hospital.id)
    assert dash2["tasks_pending"] == 0


@pytest.mark.asyncio
async def test_illegal_task_transition_rejected(db, admitted):
    adm, _hospital, _ward = admitted
    from uuid import UUID

    task = await nurse_task_service.create_task(
        db, admission_id=adm["id"], description="Wound dressing",
    )
    await nurse_task_service.update_task_status(db, UUID(task["id"]), "completed")
    # Completed is terminal — cannot reopen to in_progress.
    with pytest.raises(ValueError, match="Cannot move task"):
        await nurse_task_service.update_task_status(db, UUID(task["id"]), "in_progress")


@pytest.mark.asyncio
async def test_create_task_requires_admitted_patient(db, admitted):
    adm, hospital, _ward = admitted

    await ipd_service.discharge_admission(db, adm["id"])
    with pytest.raises(ValueError, match="non-admitted"):
        await nurse_task_service.create_task(
            db, admission_id=adm["id"], description="late task",
        )


@pytest.mark.asyncio
async def test_handover_draft_submit_acknowledge(db, admitted):
    _adm, hospital, ward = admitted
    from uuid import UUID

    created = await nurse_task_service.create_handover(
        db, shift="morning", situation="Quiet shift", recommendation="Continue plan",
        ward_id=ward.id, hospital_id=hospital.id,
    )
    assert created["status"] == "draft"

    submitted = await nurse_task_service.transition_handover(db, UUID(created["id"]), "submit")
    assert submitted["status"] == "submitted"
    assert submitted["submitted_at"] is not None

    acked = await nurse_task_service.transition_handover(db, UUID(created["id"]), "acknowledge")
    assert acked["status"] == "acknowledged"

    # Cannot acknowledge twice.
    with pytest.raises(ValueError, match="submitted handover"):
        await nurse_task_service.transition_handover(db, UUID(created["id"]), "acknowledge")


@pytest.mark.asyncio
async def test_handover_requires_a_section(db):
    with pytest.raises(ValueError, match="at least one SBAR"):
        await nurse_task_service.create_handover(db, shift="night")


@pytest.mark.asyncio
async def test_ai_draft_handover_grounds_in_census(db, admitted):
    _adm, hospital, ward = admitted

    draft = await nurse_task_service.ai_draft_handover(
        db, shift="morning", hospital_id=hospital.id,
    )
    assert draft["ai_assisted"] is True
    # Situation reflects the one admitted patient; background lists the bed.
    assert "1 patient" in draft["situation"]
    assert "GW1-01" in draft["background"]
    assert draft["assessment"]
    assert draft["recommendation"]


@pytest.mark.asyncio
async def test_http_task_and_handover_flow(client, db, admitted):
    adm, _hospital, ward = admitted

    # Create a task over HTTP.
    created = await client.post(
        "/api/nurse/tasks",
        json={"admission_id": str(adm["id"]), "description": "Check IV line",
              "task_type": "observation", "priority": "medium"},
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]

    # PATCH status (the contract the frontend already uses).
    patched = await client.patch(f"/api/nurse/tasks/{task_id}", json={"status": "in_progress"})
    assert patched.status_code == 200
    assert patched.json()["status"] == "in_progress"

    # AI draft (HITL — not persisted).
    draft = await client.post("/api/nurse/handovers/ai-draft", json={"shift": "evening"})
    assert draft.status_code == 200
    assert draft.json()["situation"]

    # Create + submit a handover, then it shows in the list.
    h = await client.post(
        "/api/nurse/handovers",
        json={"shift": "evening", "situation": "All stable", "submit": True, "ai_assisted": True},
    )
    assert h.status_code == 201
    assert h.json()["status"] == "submitted"

    listed = await client.get("/api/nurse/handovers", params={"status": "submitted"})
    assert listed.status_code == 200
    assert any(x["id"] == h.json()["id"] for x in listed.json())
