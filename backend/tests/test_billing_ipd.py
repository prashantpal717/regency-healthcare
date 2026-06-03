"""Integration tests for E5 IPD billing + packages.

Covers the IPD flow (admission → deposit credit → charges settle the
deposit → discharge) and applying a fixed-price package. Money is paise.
"""

from __future__ import annotations

import pytest

from app.services.billing import account_service, portal_service


@pytest.mark.asyncio
async def test_ipd_deposit_credit_then_settled(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent

    detail = await portal_service.open_ipd_account(db, patient.id, hospital_id=hospital.id)
    aid = detail["account_id"]
    assert detail["account_type"] == "ipd"
    assert detail["admitted_at"] is not None

    # ₹20,000 deposit before any charges → patient is in credit.
    s = await portal_service.collect_advance(db, aid, amount_paise=2_000_000, method="cash")
    assert s["advance_paise"] == 2_000_000
    assert s["paid_paise"] == 2_000_000
    assert s["balance_paise"] == -2_000_000

    # Accrue ₹20,000 of bed charges → balance settles to zero.
    await portal_service.add_charge(
        db, aid, description="ICU Bed × 2 days", category="room",
        quantity=1, unit_price_paise=2_000_000,
    )
    s2 = await account_service.account_summary(db, aid)
    assert s2["balance_paise"] == 0

    discharged = await portal_service.discharge_account(db, aid)
    assert discharged["status"] == "finalised"
    assert discharged["discharged_at"] is not None


@pytest.mark.asyncio
async def test_apply_package_posts_fixed_price(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent
    from app.models.package import Package, PackageCategory

    pkg = Package(
        code="PKG-TEST", name_en="Test Surgery Package",
        category=PackageCategory.surgery, price_paise=4_800_000, is_active=True,
    )
    db.add(pkg)
    await db.flush()

    detail = await portal_service.open_ipd_account(db, patient.id, hospital_id=hospital.id)
    aid = detail["account_id"]

    summary = await portal_service.apply_package(db, aid, pkg.id)
    assert summary["total_paise"] == 4_800_000
    assert summary["charge_count"] == 1
