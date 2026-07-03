"""Integration tests for the IPD bed-management & admission service.

Covers the bed-occupancy invariant across the admission lifecycle:

    admit (bed → occupied) → transfer (old → cleaning, new → occupied)
    → discharge (bed → cleaning)

the guard rails (double-booking a bed, transferring a discharged patient,
admitting into a blocked bed), and the Phase-2 IPD-portal additions: G13
role gating, the ADT ``bed_assignments`` ledger, admission requests (G3),
and the housekeeping turnover queue (G5).
"""

from __future__ import annotations

import uuid

import pytest
from jose import jwt

from app.config import settings
from app.models.ipd import Bed, BedStatus, Ward, WardType
from app.services import ipd_service


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


def _doctor_auth(doctor_id: uuid.UUID, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": "doctor", "doctor_id": str(doctor_id)},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def ipd_user(db):
    """A real ``ipd_coordinator`` User so ``created_by``/``assigned_by`` FKs stay valid."""
    from app.models.user import User, UserRole

    u = User(
        mobile=None,
        email=f"ipd-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.ipd_coordinator,
        is_active=True,
    )
    db.add(u)
    await db.flush()
    return u


@pytest.fixture
async def ward_with_beds(db, hospital):
    """A General ward with two vacant beds and one blocked bed."""
    ward = Ward(
        hospital_id=hospital.id,
        code="GW2",
        name_en="General Ward 2",
        ward_type=WardType.general,
    )
    db.add(ward)
    await db.flush()

    beds = [
        Bed(ward_id=ward.id, bed_number="B01", status=BedStatus.vacant),
        Bed(ward_id=ward.id, bed_number="B02", status=BedStatus.vacant),
        Bed(ward_id=ward.id, bed_number="B03", status=BedStatus.blocked),
    ]
    db.add_all(beds)
    await db.flush()
    return ward, beds


@pytest.mark.asyncio
async def test_admit_claims_bed_and_lists(db, patient_with_consent, hospital, ward_with_beds):
    patient, _user = patient_with_consent
    ward, beds = ward_with_beds

    adm = await ipd_service.create_admission(
        db,
        patient_id=patient.id,
        bed_id=beds[0].id,
        hospital_id=hospital.id,
        admission_diagnosis="Community-acquired pneumonia",
    )
    assert adm["status"] == "admitted"
    assert adm["bed_number"] == "B01"
    assert adm["ward_name"] == "General Ward 2"
    assert adm["patient_name"] == "Test Patient"
    assert adm["patient_gender"] == "M"  # Gender.male → "M"

    # Bed is now occupied.
    refreshed = await db.get(Bed, beds[0].id)
    assert refreshed.status == BedStatus.occupied

    # Ward bed counts reflect the occupancy (2 vacant initially, 1 now occupied).
    wards = await ipd_service.list_wards(db, hospital_id=hospital.id)
    gw2 = next(w for w in wards if w["code"] == "GW2")
    assert gw2["occupied_beds"] == 1
    assert gw2["vacant_beds"] == 1  # B02 still vacant (B03 is blocked)

    listed = await ipd_service.list_admissions(db, status="admitted")
    assert any(a["id"] == adm["id"] for a in listed)


@pytest.mark.asyncio
async def test_cannot_double_book_a_bed(db, patient_with_consent, hospital, ward_with_beds):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds

    await ipd_service.create_admission(db, patient_id=patient.id, bed_id=beds[0].id)

    with pytest.raises(ValueError, match="already occupied"):
        await ipd_service.create_admission(db, patient_id=patient.id, bed_id=beds[0].id)


@pytest.mark.asyncio
async def test_cannot_admit_into_blocked_bed(db, patient_with_consent, ward_with_beds):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds

    with pytest.raises(ValueError, match="blocked"):
        await ipd_service.create_admission(db, patient_id=patient.id, bed_id=beds[2].id)


@pytest.mark.asyncio
async def test_transfer_releases_old_bed(db, patient_with_consent, ward_with_beds):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds

    adm = await ipd_service.create_admission(db, patient_id=patient.id, bed_id=beds[0].id)
    moved = await ipd_service.transfer_admission(db, adm["id"], new_bed_id=beds[1].id)

    assert moved["bed_number"] == "B02"
    old = await db.get(Bed, beds[0].id)
    new = await db.get(Bed, beds[1].id)
    assert old.status == BedStatus.cleaning   # released for turnover
    assert new.status == BedStatus.occupied


@pytest.mark.asyncio
async def test_discharge_frees_bed(db, patient_with_consent, ward_with_beds):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds

    adm = await ipd_service.create_admission(db, patient_id=patient.id, bed_id=beds[0].id)
    discharged = await ipd_service.discharge_admission(db, adm["id"], free_bed_to="vacant")

    assert discharged["status"] == "discharged"
    assert discharged["discharged_at"] is not None
    bed = await db.get(Bed, beds[0].id)
    assert bed.status == BedStatus.vacant

    # A discharged admission cannot be transferred.
    with pytest.raises(ValueError, match="not admitted|Only admitted"):
        await ipd_service.transfer_admission(db, adm["id"], new_bed_id=beds[1].id)


@pytest.mark.asyncio
async def test_bed_board_nests_beds_under_wards(db, hospital, ward_with_beds):
    board = await ipd_service.bed_board(db, hospital_id=hospital.id)
    assert len(board) == 1
    entry = board[0]
    assert entry["ward"]["code"] == "GW2"
    assert len(entry["beds"]) == 3
    assert {b["bed_number"] for b in entry["beds"]} == {"B01", "B02", "B03"}


@pytest.mark.asyncio
async def test_create_admission_unknown_patient_raises(db, ward_with_beds):
    import uuid

    _ward, beds = ward_with_beds
    with pytest.raises(LookupError):
        await ipd_service.create_admission(db, patient_id=uuid.uuid4(), bed_id=beds[0].id)


# ── HTTP router smoke tests (wiring, status codes, query aliases) ─────────────

@pytest.mark.asyncio
async def test_http_admit_then_discharge(
    client, db, patient_with_consent, hospital, ward_with_beds, ipd_user
):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds
    headers = _auth("ipd_coordinator", ipd_user.id)

    resp = await client.post(
        "/api/ipd/admissions",
        json={
            "patient_id": str(patient.id),
            "bed_id": str(beds[0].id),
            "hospital_id": str(hospital.id),
            "admission_diagnosis": "Dengue fever",
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    admission_id = resp.json()["id"]

    # The `status` query alias filters the worklist feed.
    feed = await client.get(
        "/api/ipd/admissions", params={"status": "admitted"}, headers=headers
    )
    assert feed.status_code == 200
    assert any(a["id"] == admission_id for a in feed.json())

    # Discharge with no body defaults to free_bed_to="cleaning".
    out = await client.post(
        f"/api/ipd/admissions/{admission_id}/discharge", headers=headers
    )
    assert out.status_code == 200
    assert out.json()["status"] == "discharged"

    board = await client.get(
        "/api/ipd/bed-board", params={"hospital_id": str(hospital.id)}, headers=headers
    )
    bed_b01 = next(
        b for w in board.json() for b in w["beds"] if b["bed_number"] == "B01"
    )
    assert bed_b01["status"] == "cleaning"

    # Discharge dispatched a housekeeping task for the vacated bed.
    tasks = await client.get("/api/ipd/housekeeping/tasks", headers=headers)
    assert tasks.status_code == 200
    assert any(t["bed_id"] == beds[0].id.__str__() for t in tasks.json())


@pytest.mark.asyncio
async def test_http_admit_unknown_patient_is_404(client, ward_with_beds, ipd_user):
    _ward, beds = ward_with_beds
    resp = await client.post(
        "/api/ipd/admissions",
        json={"patient_id": str(uuid.uuid4()), "bed_id": str(beds[0].id)},
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert resp.status_code == 404


# ── G13: role gating ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_http_admit_without_auth_is_401(client, ward_with_beds):
    """G13: `/api/ipd/*` no longer accepts unauthenticated calls."""
    _ward, beds = ward_with_beds
    resp = await client.post(
        "/api/ipd/admissions",
        json={"patient_id": str(uuid.uuid4()), "bed_id": str(beds[0].id)},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_http_admit_wrong_role_is_403(client, ward_with_beds):
    """G13: an authenticated but unrelated role (patient) is forbidden."""
    _ward, beds = ward_with_beds
    resp = await client.post(
        "/api/ipd/admissions",
        json={"patient_id": str(uuid.uuid4()), "bed_id": str(beds[0].id)},
        headers=_auth("patient"),
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_http_bed_board_read_allows_nurse_and_front_desk(client, hospital, ward_with_beds):
    """G13: read routes accept the doc-listed read roles (nurse, front_desk)."""
    for role in ("nurse", "front_desk", "admin"):
        resp = await client.get(
            "/api/ipd/bed-board",
            params={"hospital_id": str(hospital.id)},
            headers=_auth(role),
        )
        assert resp.status_code == 200, (role, resp.text)


@pytest.mark.asyncio
async def test_http_housekeeping_rejects_non_housekeeping_role(client, ipd_user):
    """G13: `nurse`/`front_desk` (general IPD read roles) can't reach housekeeping —
    it's scoped to `housekeeping`/`ipd_coordinator`/`admin` only (doc §3.2)."""
    resp = await client.get("/api/ipd/housekeeping/tasks", headers=_auth("nurse"))
    assert resp.status_code == 403

    resp = await client.get(
        "/api/ipd/housekeeping/tasks", headers=_auth("ipd_coordinator", ipd_user.id)
    )
    assert resp.status_code == 200


# ── G2: bed_assignments ADT ledger ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_admit_transfer_discharge_writes_bed_assignment_ledger(
    db, patient_with_consent, hospital, ward_with_beds
):
    from sqlalchemy import select

    from app.models.ipd import BedAssignment

    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds

    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=beds[0].id, hospital_id=hospital.id
    )
    rows = (
        await db.execute(
            select(BedAssignment).where(BedAssignment.admission_id == adm["id"])
        )
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].bed_id == beds[0].id
    assert rows[0].released_at is None

    await ipd_service.transfer_admission(db, adm["id"], new_bed_id=beds[1].id, reason="step-down")
    rows = (
        await db.execute(
            select(BedAssignment)
            .where(BedAssignment.admission_id == adm["id"])
            .order_by(BedAssignment.assigned_at)
        )
    ).scalars().all()
    assert len(rows) == 2
    assert rows[0].bed_id == beds[0].id and rows[0].released_at is not None
    assert rows[1].bed_id == beds[1].id and rows[1].released_at is None
    assert rows[1].reason == "step-down"

    await ipd_service.discharge_admission(db, adm["id"])
    rows = (
        await db.execute(
            select(BedAssignment).where(BedAssignment.admission_id == adm["id"])
        )
    ).scalars().all()
    assert all(r.released_at is not None for r in rows)


@pytest.mark.asyncio
async def test_admission_no_is_generated_per_hospital(
    db, patient_with_consent, hospital, ward_with_beds
):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds

    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=beds[0].id, hospital_id=hospital.id
    )
    assert adm["admission_no"] is not None
    assert adm["admission_no"].startswith("RGY-IPD-")
    assert adm["admission_no"].endswith("00001")


# ── G3: admission requests ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_admission_request_lifecycle_via_http(
    client, db, patient_with_consent, hospital, doctor, ward_with_beds, ipd_user
):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds

    created = await client.post(
        "/api/ipd/admission-requests",
        json={"patient_id": str(patient.id), "urgency": "urgent"},
        headers=_doctor_auth(doctor.id),
    )
    assert created.status_code == 201, created.text
    request_id = created.json()["id"]
    assert created.json()["status"] == "requested"
    assert created.json()["doctor_name"] == "Dr. Test Doctor"

    queue = await client.get(
        "/api/ipd/admission-requests",
        params={"status": "requested"},
        headers=_auth("front_desk"),
    )
    assert any(r["id"] == request_id for r in queue.json())

    approved = await client.patch(
        f"/api/ipd/admission-requests/{request_id}",
        params={"decision": "approved"},
        json={},
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    # Admitting with admission_request_id closes the request.
    admitted = await client.post(
        "/api/ipd/admissions",
        json={
            "patient_id": str(patient.id),
            "bed_id": str(beds[0].id),
            "hospital_id": str(hospital.id),
            "admission_request_id": request_id,
            "capture_consent": True,
        },
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert admitted.status_code == 201, admitted.text

    detail = await client.get(
        "/api/ipd/admission-requests",
        params={"status": "admitted"},
        headers=_auth("front_desk"),
    )
    row = next(r for r in detail.json() if r["id"] == request_id)
    assert row["admission_id"] == admitted.json()["id"]

    # A consent row was captured for this admission.
    from sqlalchemy import select

    from app.models.consent import Consent

    consents = (
        await db.execute(
            select(Consent).where(
                Consent.patient_id == patient.id, Consent.purpose == "ipd_admission"
            )
        )
    ).scalars().all()
    assert len(consents) == 1


# ── G5: housekeeping turnover queue ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_housekeeping_task_completion_frees_bed(
    db, patient_with_consent, ward_with_beds, ipd_user
):
    from app.services import ipd_housekeeping_service

    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds

    adm = await ipd_service.create_admission(db, patient_id=patient.id, bed_id=beds[0].id)
    await ipd_service.discharge_admission(db, adm["id"])

    bed = await db.get(Bed, beds[0].id)
    assert bed.status == BedStatus.cleaning

    tasks = await ipd_housekeeping_service.list_tasks(db, status="pending")
    task = next(t for t in tasks if t["bed_id"] == beds[0].id)

    await ipd_housekeeping_service.update_task(
        db, task["id"], status="in_progress", assigned_to=ipd_user.id
    )
    completed = await ipd_housekeeping_service.update_task(db, task["id"], status="done")
    assert completed["status"] == "done"
    assert completed["completed_at"] is not None

    bed = await db.get(Bed, beds[0].id)
    assert bed.status == BedStatus.vacant


# ── Doctor-portal read-through (Phase 0 migration) ───────────────────────────

@pytest.mark.asyncio
async def test_doctor_portal_ipd_reads_db_admission(
    client, db, patient_with_consent, hospital, doctor, ward_with_beds
):
    """A real admission must surface in the doctor portal's IPD list/detail,
    proving the in-memory ``_IPD`` seed has been migrated to the DB."""
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds

    adm = await ipd_service.create_admission(
        db,
        patient_id=patient.id,
        bed_id=beds[0].id,
        attending_doctor_id=doctor.id,
        hospital_id=hospital.id,
        admission_diagnosis="Acute coronary syndrome",
    )

    # List: the DB admission appears (and the fictional seed "adm-1" does not).
    listed = await client.get("/api/doctor/ipd")
    assert listed.status_code == 200
    ids = [a["id"] for a in listed.json()]
    assert str(adm["id"]) in ids
    assert "adm-1" not in ids

    row = next(a for a in listed.json() if a["id"] == str(adm["id"]))
    assert row["patient_name"] == "Test Patient"
    assert row["doctor_name"] == "Dr. Test Doctor"
    assert row["ward"] == "General Ward 2"
    assert row["bed_number"] == "B01"
    assert row["status"] == "ADMITTED"

    # Detail resolves the same DB admission.
    detail = await client.get(f"/api/doctor/ipd/{adm['id']}")
    assert detail.status_code == 200
    assert detail.json()["admission_diagnosis"] == "Acute coronary syndrome"

    # Discharge through the doctor portal flips the DB row + frees the bed.
    out = await client.post(
        f"/api/doctor/ipd/{adm['id']}/discharge",
        json={"summary": {
            "admission_reason": "ACS",
            "hospital_course": "Stable",
            "procedures": "None",
            "medications_on_discharge": "Aspirin",
            "follow_up_plan": "OPD in 1 week",
        }},
    )
    assert out.status_code == 200
    assert out.json()["status"] == "DISCHARGED"


@pytest.mark.asyncio
async def test_doctor_portal_ipd_falls_back_to_seed_when_db_empty(client):
    """With no DB admissions, the doctor portal still serves the demo seed —
    so the rewire is zero-regression for fresh databases."""
    listed = await client.get("/api/doctor/ipd")
    assert listed.status_code == 200
    ids = [a["id"] for a in listed.json()]
    assert "adm-1" in ids  # in-memory fallback intact


@pytest.mark.asyncio
async def test_seed_ipd_builds_wards_beds_and_admissions(
    db, patient_with_consent, hospital, doctor
):
    """The demo seed helper creates a ward layout and a live census."""
    from seed import seed_ipd

    patient, _user = patient_with_consent
    await seed_ipd(db, [patient], [doctor], {"test": hospital})

    wards = await ipd_service.list_wards(db, hospital_id=hospital.id)
    assert {w["code"] for w in wards} == {"ICU", "GW2", "PVT"}

    # One patient was admitted into a bed; a bed is now occupied.
    admissions = await ipd_service.list_admissions(db, status="admitted")
    assert len(admissions) == 1
    assert admissions[0]["patient_name"] == "Test Patient"
    assert admissions[0]["bed_number"] is not None

    # Nurse-recorded vitals were seeded for the admitted patient.
    from app.models.patient import Vital
    from sqlalchemy import select

    vitals = (
        await db.execute(select(Vital).where(Vital.patient_id == patient.id))
    ).scalars().all()
    assert len(vitals) == 2


# ── G3/G11: doctor-portal advise-admission + canvas rewire ──────────────────

@pytest.mark.asyncio
async def test_advise_admission_creates_request(client, patient_with_consent, doctor):
    patient, _user = patient_with_consent

    resp = await client.post(
        "/api/doctor/ipd/advise-admission",
        json={"patient_id": str(patient.id), "urgency": "urgent"},
        headers=_doctor_auth(doctor.id),
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "requested"


@pytest.mark.asyncio
async def test_advise_admission_rejects_demo_patient_id(client, doctor):
    resp = await client.post(
        "/api/doctor/ipd/advise-admission",
        json={"patient_id": "p-101"},
        headers=_doctor_auth(doctor.id),
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_doctor_canvas_reads_real_db_admission(
    client, db, patient_with_consent, hospital, ward_with_beds
):
    """G11: the patient-lookup path (canvas fallback) reads the real DB
    admission for a patient with no explicit `_CANVAS` seed, instead of the
    legacy in-memory `_IPD` fixture."""
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds

    await ipd_service.create_admission(
        db,
        patient_id=patient.id,
        bed_id=beds[0].id,
        hospital_id=hospital.id,
        admission_diagnosis="Dengue fever with warning signs",
    )

    resp = await client.get(f"/api/doctor/patients/{patient.id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Test Patient"
    assert body["visit_history"][0]["diagnosis"] == "Dengue fever with warning signs"
    assert body["visit_history"][0]["encounter_type"] == "IPD"
