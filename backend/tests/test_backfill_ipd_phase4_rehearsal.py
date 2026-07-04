"""Tests for the IPD Phase 4 data-migration rehearsal backfill script.

Covers the three independent repairs (docs/ipd-portal-design.md §8 item
2): bed-class defaults derived from ward type, opening a bed_assignments
ledger row for admissions that predate one, and generating admission
numbers — each idempotent across a re-run.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models.billing_catalog import Tariff, TariffCategory
from app.models.ipd import (
    Admission,
    AdmissionStatus,
    Bed,
    BedAssignment,
    BedClass,
    BedClassTariff,
    Ward,
    WardType,
)
from backfill_ipd_phase4_rehearsal import rehearse


@pytest.fixture
async def wards(db, hospital):
    icu = Ward(
        hospital_id=hospital.id, code="ICU-R", name_en="ICU Rehearsal", ward_type=WardType.icu
    )
    private = Ward(
        hospital_id=hospital.id, code="PVT-R", name_en="Private Rehearsal",
        ward_type=WardType.private,
    )
    maternity = Ward(
        hospital_id=hospital.id, code="MAT-R", name_en="Maternity Rehearsal",
        ward_type=WardType.maternity,
    )
    db.add_all([icu, private, maternity])
    await db.flush()
    return {"icu": icu, "private": private, "maternity": maternity}


@pytest.mark.asyncio
async def test_bed_class_defaults_derived_from_ward_type(db, wards):
    icu_bed = Bed(ward_id=wards["icu"].id, bed_number="I01")
    private_bed = Bed(ward_id=wards["private"].id, bed_number="P01")
    maternity_bed = Bed(ward_id=wards["maternity"].id, bed_number="M01")
    db.add_all([icu_bed, private_bed, maternity_bed])
    await db.commit()

    await rehearse(db)

    await db.refresh(icu_bed)
    await db.refresh(private_bed)
    await db.refresh(maternity_bed)
    assert icu_bed.bed_class == BedClass.icu
    assert private_bed.bed_class == BedClass.private
    assert maternity_bed.bed_class == BedClass.general  # no dedicated class — safe default


@pytest.mark.asyncio
async def test_opens_bed_assignment_for_admission_missing_one(
    db, patient_with_consent, hospital, wards
):
    patient, _user = patient_with_consent
    bed = Bed(ward_id=wards["icu"].id, bed_number="I02")
    db.add(bed)
    await db.flush()

    tariff = Tariff(
        code="REHEARSAL-ICU", name_en="Rehearsal ICU Bed", category=TariffCategory.bed,
        base_price_paise=800_000,
    )
    db.add(tariff)
    await db.flush()
    db.add(BedClassTariff(hospital_id=hospital.id, bed_class=BedClass.icu, tariff_id=tariff.id))

    # Admission created directly via the model (bypassing ipd_service),
    # simulating a pre-G2 row with no bed_assignments ledger entry.
    adm = Admission(
        patient_id=patient.id, hospital_id=hospital.id, bed_id=bed.id,
        status=AdmissionStatus.admitted, admitted_at=datetime.now(timezone.utc) - timedelta(days=3),
    )
    db.add(adm)
    await db.commit()

    await rehearse(db)

    assignments = (
        await db.execute(select(BedAssignment).where(BedAssignment.admission_id == adm.id))
    ).scalars().all()
    assert len(assignments) == 1
    assert assignments[0].released_at is None
    assert assignments[0].bed_class == BedClass.icu
    assert assignments[0].tariff_item_id == tariff.id

    # Re-run — must not open a second ledger row.
    await rehearse(db)
    assignments_again = (
        await db.execute(select(BedAssignment).where(BedAssignment.admission_id == adm.id))
    ).scalars().all()
    assert len(assignments_again) == 1


@pytest.mark.asyncio
async def test_generates_admission_number_and_is_idempotent(
    db, patient_with_consent, hospital, wards
):
    patient, _user = patient_with_consent
    bed = Bed(ward_id=wards["private"].id, bed_number="P02")
    db.add(bed)
    await db.flush()

    admitted_at = datetime(2026, 3, 15, tzinfo=timezone.utc)
    adm = Admission(
        patient_id=patient.id, hospital_id=hospital.id, bed_id=bed.id,
        status=AdmissionStatus.admitted, admitted_at=admitted_at,
    )
    db.add(adm)
    await db.commit()

    await rehearse(db)
    await db.refresh(adm)
    assert adm.admission_no is not None
    assert adm.admission_no.startswith("RGY-IPD-26-")  # year of admitted_at, not today

    first_no = adm.admission_no
    await rehearse(db)
    await db.refresh(adm)
    assert adm.admission_no == first_no  # unchanged on re-run
