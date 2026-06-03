"""Integration tests for the E4 billing portal service.

Covers counter collection (auto-invoice + payment + status) and the
role-based discount approval ceiling. Money is integer paise.
"""

from __future__ import annotations

import pytest

from app.models.billing_account import ChargeSource
from app.models.invoice import LineItemCategory
from app.services.billing import account_service, portal_service


async def _account_with_charge(db, patient, hospital, paise=50_000):
    account = await account_service.get_or_create_account(
        db, patient.id, hospital_id=hospital.id,
    )
    await account_service.post_charge(
        db, account,
        source=ChargeSource.front_desk, category=LineItemCategory.consultation,
        description="Consultation", quantity=1, unit_price_paise=paise, is_taxable=False,
    )
    return account


@pytest.mark.asyncio
async def test_collect_payment_settles_invoice(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent
    account = await _account_with_charge(db, patient, hospital, paise=50_000)

    receipt = await portal_service.collect_payment(
        db, account.id, amount_paise=50_000, method="cash",
    )
    assert receipt["amount_paise"] == 50_000
    assert receipt["invoice_total_paise"] == 50_000
    assert receipt["invoice_paid_paise"] == 50_000
    assert receipt["balance_paise"] == 0
    assert receipt["receipt_no"].startswith("RCP-")

    summary = await account_service.account_summary(db, account.id)
    assert summary["paid_paise"] == 50_000
    assert summary["balance_paise"] == 0


@pytest.mark.asyncio
async def test_partial_collection_marks_partial(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent
    account = await _account_with_charge(db, patient, hospital, paise=50_000)

    receipt = await portal_service.collect_payment(
        db, account.id, amount_paise=20_000, method="upi",
    )
    assert receipt["invoice_paid_paise"] == 20_000
    assert receipt["balance_paise"] == 30_000


@pytest.mark.asyncio
async def test_discount_over_cashier_limit_rejected(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent
    account = await _account_with_charge(db, patient, hospital, paise=200_000)

    # Cashier ceiling is ₹500 (50_000 paise); ₹1,000 must be rejected.
    with pytest.raises(PermissionError):
        await portal_service.apply_discount(
            db, account.id, amount_paise=100_000, reason="loyalty", role="cashier",
        )

    # Finance has a much higher ceiling — same discount is allowed.
    summary = await portal_service.apply_discount(
        db, account.id, amount_paise=100_000, reason="loyalty", role="finance",
    )
    assert summary["total_paise"] == 100_000  # 200000 charge − 100000 discount
