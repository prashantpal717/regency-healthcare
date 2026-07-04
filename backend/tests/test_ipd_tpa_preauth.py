"""Tests for the TPA pre-auth admit-wizard step (IPD portal Phase 3, D4).

Covers: admitting with a ``preauth`` payload opens an ``InsuranceClaim``
already in ``preauth`` status carrying the generic D4 fields; admitting with
``preauth`` but no ``billing_account_id`` is rejected; the billing-clearance
endpoint reports the outstanding balance a cashier checks before clearing
the discharge billing gate.
"""

from __future__ import annotations

import uuid

import pytest
from jose import jwt
from sqlalchemy import select

from app.config import settings
from app.models.billing_account import ChargeSource
from app.models.billing_catalog import Payer, PayerType
from app.models.insurance_claim import InsuranceClaim
from app.models.invoice import LineItemCategory
from app.models.ipd import Bed, Ward, WardType
from app.services.billing import account_service


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def ipd_user(db):
    from app.models.user import User, UserRole

    u = User(
        mobile=None, email=f"ipd-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.ipd_coordinator, is_active=True,
    )
    db.add(u)
    await db.flush()
    return u


@pytest.fixture
async def ward_with_bed(db, hospital):
    ward = Ward(
        hospital_id=hospital.id, code="TPA", name_en="TPA Ward", ward_type=WardType.general,
    )
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="T01")
    db.add(bed)
    await db.flush()
    return ward, bed


@pytest.fixture
async def payer(db):
    p = Payer(code="TPA-IPD", type=PayerType.tpa, name="IPD Test TPA", is_active=True)
    db.add(p)
    await db.flush()
    return p


@pytest.mark.asyncio
async def test_admit_with_preauth_opens_claim_in_preauth_status(
    client, db, patient_with_consent, hospital, ward_with_bed, payer, ipd_user
):
    patient, _user = patient_with_consent
    _ward, bed = ward_with_bed
    account = await account_service.get_or_create_account(db, patient.id, hospital_id=hospital.id)
    await db.commit()

    resp = await client.post(
        "/api/ipd/admissions",
        json={
            "patient_id": str(patient.id),
            "bed_id": str(bed.id),
            "hospital_id": str(hospital.id),
            "billing_account_id": str(account.id),
            "preauth": {
                "payer_id": str(payer.id),
                "policy_no": "POL-99",
                "member_id": "MEM-99",
                "sum_insured_paise": 50_000_000,
                "estimated_cost_paise": 8_000_000,
                "preauth_no": "PA-99",
                "approved_amount_paise": 7_000_000,
                "valid_until": "2026-12-31",
                "document_ref": "doc-ref-1",
            },
        },
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert resp.status_code == 201, resp.text

    claim = (
        await db.execute(
            select(InsuranceClaim).where(InsuranceClaim.account_id == account.id)
        )
    ).scalar_one()
    assert claim.status.value == "preauth"
    assert claim.preauth_no == "PA-99"
    assert claim.approved_paise == 7_000_000
    assert claim.sum_insured_paise == 50_000_000
    assert claim.document_ref == "doc-ref-1"
    assert claim.preauth_valid_until.isoformat() == "2026-12-31"


@pytest.mark.asyncio
async def test_admit_with_preauth_requires_billing_account(
    client, db, patient_with_consent, hospital, ward_with_bed, payer, ipd_user
):
    patient, _user = patient_with_consent
    _ward, bed = ward_with_bed

    resp = await client.post(
        "/api/ipd/admissions",
        json={
            "patient_id": str(patient.id),
            "bed_id": str(bed.id),
            "hospital_id": str(hospital.id),
            "preauth": {"payer_id": str(payer.id)},
        },
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert resp.status_code == 400
    assert "billing_account_id" in resp.text


@pytest.mark.asyncio
async def test_billing_clearance_reports_outstanding_balance(
    client, db, patient_with_consent, hospital, ward_with_bed, ipd_user
):
    patient, _user = patient_with_consent
    _ward, bed = ward_with_bed
    account = await account_service.get_or_create_account(db, patient.id, hospital_id=hospital.id)
    await account_service.post_charge(
        db, account, source=ChargeSource.ipd, category=LineItemCategory.room,
        description="Room rent", quantity=1, unit_price_paise=1_500_00,
    )
    await db.commit()

    resp = await client.post(
        "/api/ipd/admissions",
        json={
            "patient_id": str(patient.id),
            "bed_id": str(bed.id),
            "hospital_id": str(hospital.id),
            "billing_account_id": str(account.id),
        },
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert resp.status_code == 201, resp.text
    admission_id = resp.json()["id"]

    clearance = await client.get(
        f"/api/ipd/admissions/{admission_id}/billing-clearance",
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert clearance.status_code == 200, clearance.text
    body = clearance.json()
    assert body["outstanding_paise"] == 1_500_00
    assert body["is_clear"] is False


@pytest.mark.asyncio
async def test_billing_clearance_clear_when_no_billing_account(
    client, db, patient_with_consent, hospital, ward_with_bed, ipd_user
):
    patient, _user = patient_with_consent
    _ward, bed = ward_with_bed

    resp = await client.post(
        "/api/ipd/admissions",
        json={
            "patient_id": str(patient.id),
            "bed_id": str(bed.id),
            "hospital_id": str(hospital.id),
        },
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert resp.status_code == 201, resp.text
    admission_id = resp.json()["id"]

    clearance = await client.get(
        f"/api/ipd/admissions/{admission_id}/billing-clearance",
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert clearance.status_code == 200
    assert clearance.json()["is_clear"] is True
