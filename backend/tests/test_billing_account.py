"""Integration tests for the E3 billing accrual ledger.

Exercises the consolidated billing core — account → charges → invoice →
summary — directly against the service layer. Asserts the money invariant
(integer paise) and that the invoice mirrors the posted charges.
"""

from __future__ import annotations

import pytest

from app.models.billing_account import ChargeSource
from app.models.invoice import InvoiceStatus, LineItemCategory
from app.services.billing import account_service


@pytest.mark.asyncio
async def test_account_charges_and_invoice(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent

    account = await account_service.get_or_create_account(
        db, patient.id, hospital_id=hospital.id,
    )
    assert account.account_number is not None
    assert account.status.value == "open"

    # Ad-hoc, non-taxable consultation charge (₹500).
    c1 = await account_service.post_charge(
        db, account,
        source=ChargeSource.front_desk,
        category=LineItemCategory.consultation,
        description="Consultation",
        quantity=1, unit_price_paise=50_000, is_taxable=False,
    )
    assert c1.total_paise == 50_000
    assert c1.gst_paise == 0

    # Taxable consumable: 2 × ₹100 @ 12% GST = 20000 + 2400 = 22400 paise.
    c2 = await account_service.post_charge(
        db, account,
        source=ChargeSource.pharmacy,
        category=LineItemCategory.pharmacy,
        description="Sterile gloves",
        quantity=2, unit_price_paise=10_000, gst_rate=12.0, is_taxable=True,
    )
    assert c2.gst_paise == 2_400
    assert c2.total_paise == 22_400

    summary = await account_service.account_summary(db, account.id)
    assert summary["charges_paise"] == 70_000   # 50000 + 20000 gross
    assert summary["tax_paise"] == 2_400
    assert summary["total_paise"] == 72_400
    assert summary["paid_paise"] == 0
    assert summary["balance_paise"] == 72_400

    invoice = await account_service.generate_invoice(
        db, account, invoice_number="INV-TEST-0001", status=InvoiceStatus.unpaid,
    )
    assert invoice.account_id == account.id
    assert invoice.subtotal == 70_000
    assert invoice.tax == 2_400
    assert invoice.total == 72_400
    # Both charges are now flagged as invoiced (no double-billing).
    assert c1.invoice_id == invoice.id
    assert c2.invoice_id == invoice.id

    # Charges are flagged invoiced → a second pass finds nothing to bill.
    remaining = await account_service.account_charges(db, account.id, uninvoiced_only=True)
    assert remaining == []
