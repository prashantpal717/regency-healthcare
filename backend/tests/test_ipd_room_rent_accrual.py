"""Tests for the nightly IPD room-rent accrual job (G7).

The job opens its own `AsyncSessionLocal()` session (it runs as a
scheduled task, not behind a request), so fixture data must be committed
(not just flushed) before calling it — same convention as any other
cross-session job test in this suite.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.billing_account import BillingAccount, BillingAccountStatus, Charge, ChargeSource
from app.models.billing_catalog import Tariff, TariffCategory
from app.models.invoice import LineItemCategory
from app.models.ipd import Bed, BedClass, BedClassTariff, Ward, WardType
from app.services import ipd_service
from app.tasks.ipd_room_rent_accrual import _accrue


@pytest.fixture
async def admitted_with_billing(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent

    ward = Ward(
        hospital_id=hospital.id, code="ACC", name_en="Accrual Ward", ward_type=WardType.general,
    )
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="A01", bed_class=BedClass.general)
    db.add(bed)

    tariff = Tariff(
        code="TEST-BED-GEN", name_en="Test General Bed", category=TariffCategory.bed,
        base_price_paise=150_000,
    )
    db.add(tariff)
    await db.flush()
    db.add(BedClassTariff(hospital_id=hospital.id, bed_class=BedClass.general, tariff_id=tariff.id))

    account = BillingAccount(patient_id=patient.id, status=BillingAccountStatus.open)
    db.add(account)
    await db.flush()

    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id, hospital_id=hospital.id,
        billing_account_id=account.id,
    )
    await db.commit()
    return adm, account, tariff


@pytest.mark.asyncio
async def test_accrual_posts_one_room_charge_per_day(db, admitted_with_billing):
    _adm, account, tariff = admitted_with_billing

    await _accrue()

    charges = (
        await db.execute(select(Charge).where(Charge.account_id == account.id))
    ).scalars().all()
    assert len(charges) == 1
    charge = charges[0]
    assert charge.source == ChargeSource.ipd
    assert charge.category == LineItemCategory.room
    assert charge.total_paise == tariff.base_price_paise


@pytest.mark.asyncio
async def test_accrual_is_idempotent_within_the_same_day(db, admitted_with_billing):
    _adm, account, _tariff = admitted_with_billing

    await _accrue()
    await _accrue()  # simulate a re-run (restart, manual trigger)

    charges = (
        await db.execute(select(Charge).where(Charge.account_id == account.id))
    ).scalars().all()
    assert len(charges) == 1


@pytest.mark.asyncio
async def test_accrual_skips_admission_without_billing_account(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent
    ward = Ward(
        hospital_id=hospital.id, code="NOBILL", name_en="No Billing Ward",
        ward_type=WardType.general,
    )
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="N01", bed_class=BedClass.general)
    db.add(bed)
    await db.flush()

    await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id, hospital_id=hospital.id
    )
    await db.commit()

    await _accrue()  # should not raise, and post nothing

    charges = (await db.execute(select(Charge))).scalars().all()
    assert charges == []
