"""Integration tests for E6 insurance/TPA claims.

Walks a claim through preauth → submit → approve → settle and asserts the
TPA payout posts to the account (residual = patient co-pay), plus terminal
re-settlement is rejected. Money is integer paise.
"""

from __future__ import annotations

import pytest

from app.models.billing_account import ChargeSource
from app.models.billing_catalog import Payer, PayerType
from app.models.invoice import LineItemCategory
from app.services.billing import account_service, claim_service


@pytest.mark.asyncio
async def test_claim_lifecycle_settles_account(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent

    payer = Payer(code="TPA-TEST", type=PayerType.tpa, name="Test TPA", is_active=True)
    db.add(payer)
    await db.flush()

    account = await account_service.get_or_create_account(db, patient.id, hospital_id=hospital.id)
    await account_service.post_charge(
        db, account, source=ChargeSource.manual, category=LineItemCategory.other,
        description="IPD stay", quantity=1, unit_price_paise=5_000_000, is_taxable=False,
    )
    await db.commit()

    claim = await claim_service.create_claim(
        db, account_id=account.id, payer_id=payer.id,
        policy_no="POL-1", member_id="MEM-1", claimed_paise=5_000_000,
    )
    cid = claim["id"]
    assert claim["status"] == "eligibility"
    assert claim["claim_number"].startswith("CLM-")

    await claim_service.apply_transition(
        db, cid, "preauth", data={"preauth_no": "PA-1", "approved_paise": 4_500_000},
    )
    await claim_service.apply_transition(db, cid, "submit", data={"payer_claim_no": "PC-1"})
    approved = await claim_service.apply_transition(
        db, cid, "approve", data={"approved_paise": 4_500_000, "copay_paise": 500_000},
    )
    assert approved["status"] == "approved"

    settled = await claim_service.apply_transition(
        db, cid, "settle", data={"settled_paise": 4_500_000},
    )
    assert settled["status"] == "settled"
    assert settled["settled_paise"] == 4_500_000
    # Event history accumulated across the transitions.
    assert len(settled["events"]) >= 5

    # The TPA payout posted to the account; the residual is the patient co-pay.
    s = await account_service.account_summary(db, account.id)
    assert s["paid_paise"] == 4_500_000
    assert s["balance_paise"] == 500_000

    # A settled claim is terminal — further transitions are rejected.
    with pytest.raises(claim_service.ClaimError):
        await claim_service.apply_transition(db, cid, "settle", data={})


@pytest.mark.asyncio
async def test_settle_before_approve_rejected(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent
    payer = Payer(code="TPA-T2", type=PayerType.insurer, name="Test Insurer", is_active=True)
    db.add(payer)
    await db.flush()
    account = await account_service.get_or_create_account(db, patient.id, hospital_id=hospital.id)
    await db.commit()

    claim = await claim_service.create_claim(
        db, account_id=account.id, payer_id=payer.id,
        policy_no="P", member_id="M", claimed_paise=100_000,
    )
    with pytest.raises(claim_service.ClaimError):
        await claim_service.apply_transition(
            db, claim["id"], "settle", data={"settled_paise": 100_000},
        )
