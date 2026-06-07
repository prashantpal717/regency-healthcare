"""HR programme S4.2 — statutory file export tests (PF ECR, ESIC, 24Q, Form 16 Part B)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import statutory_export_service
from app.services.billing.money import to_paise


async def _seed_finalised(db: AsyncSession, *, month: int, year: int):
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital
    from app.models.payroll import PayrollRun, PayrollRunStatus, Payslip

    h = Hospital(
        name_en="X",
        name_hi="x",
        slug=f"x-{uuid.uuid4().hex[:8]}",
        city="Kanpur",
        phone="1",
        emergency_phone="9228052805",
        total_beds=1,
        icu_beds=1,
        established_year=2001,
    )
    db.add(h)
    await db.flush()
    emp = Employee(
        employee_code=f"X-{uuid.uuid4().hex[:6]}",
        uan="100200300400",
        esic_number="3100000000",
        pan="ABCDE1234F",
        full_name="Export Nurse",
        hospital_id=h.id,
        employment_type=EmploymentType.full_time,
        status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    run = PayrollRun(
        period_month=month,
        period_year=year,
        status=PayrollRunStatus.finalised,
        run_date=datetime.now(timezone.utc),
    )
    db.add(run)
    await db.flush()
    db.add(
        Payslip(
            payroll_run_id=run.id,
            employee_id=emp.id,
            employee_name=emp.full_name,
            period_month=month,
            period_year=year,
            total_calendar_days=30,
            paid_days=30,
            lop_days=0,
            gross_paise=to_paise(20000),
            deductions_paise=to_paise(2535),
            net_paise=to_paise(17465),
            earnings=[
                {
                    "code": "BASIC",
                    "name_en": "Basic",
                    "name_hi": None,
                    "amount_paise": to_paise(15000),
                }
            ],
            deductions=[
                {"code": "PF", "name_en": "PF", "name_hi": None, "amount_paise": to_paise(1800)},
                {"code": "ESIC", "name_en": "ESIC", "name_hi": None, "amount_paise": to_paise(150)},
                {"code": "TDS", "name_en": "TDS", "name_hi": None, "amount_paise": to_paise(585)},
            ],
            employer_contributions=[
                {
                    "code": "PF_ER",
                    "name_en": "PF (employer)",
                    "name_hi": None,
                    "amount_paise": to_paise(1800),
                },
            ],
        )
    )
    await db.flush()
    return emp, run


async def test_pf_ecr_format(db: AsyncSession) -> None:
    emp, run = await _seed_finalised(db, month=4, year=2025)
    ecr = await statutory_export_service.pf_ecr(db, run.id)
    assert "#~#~" in ecr
    assert "100200300400" in ecr  # UAN
    # PF wage = ee / 12% = ₹15,000 → appears in rupees.
    assert "15000" in ecr


async def test_esic_csv(db: AsyncSession) -> None:
    emp, run = await _seed_finalised(db, month=4, year=2025)
    csv_text = await statutory_export_service.esic_csv(db, run.id)
    assert "IP Number" in csv_text
    assert "3100000000" in csv_text  # IP number
    assert "Export Nurse" in csv_text


async def test_24q_csv(db: AsyncSession) -> None:
    emp, run = await _seed_finalised(db, month=4, year=2025)
    csv_text = await statutory_export_service.tds_24q_csv(db, 2025, 1)
    assert "PAN" in csv_text
    assert "XXXXXX234F" in csv_text  # masked PAN
    assert "585" in csv_text  # TDS rupees


async def test_24q_invalid_quarter(db: AsyncSession) -> None:
    with pytest.raises(ValueError, match="quarter"):
        await statutory_export_service.tds_24q_csv(db, 2025, 7)


async def test_form16_part_b(db: AsyncSession) -> None:
    from app.models.statutory import Statute, StatutoryConfig

    db.add(
        StatutoryConfig(
            statute=Statute.tds,
            state=None,
            label="TDS",
            params={
                "enabled": True,
                "new": {
                    "std_deduction_paise": to_paise(75000),
                    "rebate_taxable_upto_paise": to_paise(700000),
                    "cess_pct": 4,
                    "slabs": [],
                },
            },
            effective_from=date(2024, 4, 1),
        )
    )
    await db.flush()
    emp, run = await _seed_finalised(db, month=4, year=2025)
    sheet = await statutory_export_service.form16_part_b(db, emp.id, 2025)
    assert "PART B" in sheet
    assert "Standard deduction" in sheet
    assert "XXXXXX234F" in sheet
