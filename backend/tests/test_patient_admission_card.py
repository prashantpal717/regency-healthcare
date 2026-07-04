"""Tests for the patient-portal "My admission" card (IPD portal Phase 3).

GET /api/patients/me/admission surfaces the active stay (ward/bed/doctor/
day count/billing link), or — for up to 14 days post-discharge — the signed
discharge summary, and never shows an unreviewed AI draft (HITL).
"""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ipd import Bed, DischargeSummary, DischargeSummaryStatus, Ward, WardType
from app.services import ipd_service


@pytest.fixture
async def ward_with_bed(db: AsyncSession, hospital):
    ward = Ward(
        hospital_id=hospital.id, code="PPC", name_en="Portal Card Ward",
        ward_type=WardType.general,
    )
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="P01")
    db.add(bed)
    await db.flush()
    return ward, bed


async def test_no_admission_returns_null(
    client: httpx.AsyncClient, auth_token: str,
) -> None:
    r = await client.get(
        "/api/patients/me/admission", headers={"Authorization": f"Bearer {auth_token}"}
    )
    assert r.status_code == 200
    assert r.json() is None


async def test_active_admission_shows_ward_bed_and_day_count(
    client: httpx.AsyncClient, auth_token: str, db: AsyncSession,
    patient_with_consent, hospital, ward_with_bed,
) -> None:
    patient, _user = patient_with_consent
    ward, bed = ward_with_bed
    await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id, hospital_id=hospital.id,
    )
    await db.commit()

    r = await client.get(
        "/api/patients/me/admission", headers={"Authorization": f"Bearer {auth_token}"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "admitted"
    assert body["ward_name"] == ward.name_en
    assert body["bed_number"] == "P01"
    assert body["day_count"] == 1
    assert body["discharge_summary_final_text"] is None


async def test_unreviewed_ai_draft_never_shown(
    client: httpx.AsyncClient, auth_token: str, db: AsyncSession,
    patient_with_consent, hospital, ward_with_bed,
) -> None:
    patient, _user = patient_with_consent
    _ward, bed = ward_with_bed
    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id, hospital_id=hospital.id,
    )
    db.add(
        DischargeSummary(
            admission_id=adm["id"], ai_draft="unreviewed draft",
            status=DischargeSummaryStatus.draft,
        )
    )
    await db.commit()

    r = await client.get(
        "/api/patients/me/admission", headers={"Authorization": f"Bearer {auth_token}"}
    )
    assert r.status_code == 200
    assert r.json()["discharge_summary_final_text"] is None


async def test_signed_discharge_summary_shown_after_discharge(
    client: httpx.AsyncClient, auth_token: str, db: AsyncSession,
    patient_with_consent, hospital, ward_with_bed,
) -> None:
    patient, _user = patient_with_consent
    _ward, bed = ward_with_bed
    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id, hospital_id=hospital.id,
    )
    db.add(
        DischargeSummary(
            admission_id=adm["id"], final_text="Signed summary text",
            status=DischargeSummaryStatus.accepted,
        )
    )
    await ipd_service.discharge_admission(db, adm["id"])
    await db.commit()

    r = await client.get(
        "/api/patients/me/admission", headers={"Authorization": f"Bearer {auth_token}"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "discharged"
    assert body["discharge_summary_final_text"] == "Signed summary text"
