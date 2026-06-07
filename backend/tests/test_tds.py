"""HR programme S4.1 — TDS + Form 16 / 24Q tests.

Unit-tests the regime-aware TDS maths and the FY aggregation for Form 16 and
24Q over finalised payslips.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.statutory import Statute, StatutoryConfig
from app.services import payroll_service, statutory_service
from app.services.billing.money import to_paise

_TDS_PARAMS = {
    "enabled": True,
    "new": {
        "std_deduction_paise": to_paise(75000),
        "rebate_taxable_upto_paise": to_paise(700000),
        "cess_pct": 4,
        "slabs": [
            {"upto_paise": to_paise(300000), "rate": 0},
            {"upto_paise": to_paise(700000), "rate": 5},
            {"upto_paise": to_paise(1000000), "rate": 10},
            {"upto_paise": None, "rate": 30},
        ],
    },
    "old": {
        "std_deduction_paise": to_paise(50000),
        "rebate_taxable_upto_paise": to_paise(500000),
        "cess_pct": 4,
        "slabs": [
            {"upto_paise": to_paise(250000), "rate": 0},
            {"upto_paise": to_paise(500000), "rate": 5},
            {"upto_paise": None, "rate": 20},
        ],
    },
}


def _cfg() -> StatutoryConfig:
    return StatutoryConfig(
        statute=Statute.tds,
        state=None,
        label="TDS",
        params=_TDS_PARAMS,
        effective_from=date(2024, 4, 1),
    )


def test_tds_rebate_zeroes_low_earner() -> None:
    # ₹6L gross, new regime → taxable ₹5.25L ≤ ₹7L rebate ceiling → no TDS.
    assert statutory_service.compute_tds(_cfg(), "new", to_paise(600000), 0) == 0


def test_tds_new_regime_above_rebate() -> None:
    # ₹12L gross, new regime → taxable ₹11.25L → tax due, monthly > 0.
    monthly = statutory_service.compute_tds(_cfg(), "new", to_paise(1200000), 0)
    # 5% of 4L + 10% of 3L + 30% of 1.25L = 20000+30000+37500 = 87500; +4% cess
    # = 91000/yr → ~7583/mo.
    assert monthly == round(to_paise(91000) / 12)


def test_old_regime_declarations_reduce_tax() -> None:
    gross = to_paise(900000)
    without = statutory_service.compute_tds(_cfg(), "old", gross, 0)
    withdec = statutory_service.compute_tds(_cfg(), "old", gross, to_paise(150000))
    assert withdec < without


async def _finalised_payslip_with_tds(db: AsyncSession, *, month: int, year: int, tds_paise: int):
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital
    from app.models.payroll import PayrollRun, PayrollRunStatus, Payslip

    h = Hospital(
        name_en="T",
        name_hi="x",
        slug=f"t-{uuid.uuid4().hex[:8]}",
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
        employee_code=f"T-{uuid.uuid4().hex[:6]}",
        pan="ABCDE1234F",
        full_name="Tax Nurse",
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
            gross_paise=to_paise(100000),
            deductions_paise=tds_paise,
            net_paise=to_paise(100000) - tds_paise,
            earnings=[
                {
                    "code": "BASIC",
                    "name_en": "Basic",
                    "name_hi": None,
                    "amount_paise": to_paise(100000),
                }
            ],
            deductions=[
                {"code": "TDS", "name_en": "TDS", "name_hi": None, "amount_paise": tds_paise}
            ],
        )
    )
    await db.flush()
    return emp


async def test_form16_aggregates_fy(db: AsyncSession) -> None:
    # Two months in FY2025-26 (Apr 2025, May 2025).
    emp = await _finalised_payslip_with_tds(db, month=4, year=2025, tds_paise=to_paise(5000))
    # add a second month for the same employee
    from app.models.payroll import PayrollRun, PayrollRunStatus, Payslip

    run = PayrollRun(
        period_month=5,
        period_year=2025,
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
            period_month=5,
            period_year=2025,
            total_calendar_days=31,
            paid_days=31,
            lop_days=0,
            gross_paise=to_paise(100000),
            deductions_paise=to_paise(5000),
            net_paise=to_paise(95000),
            earnings=[],
            deductions=[
                {"code": "TDS", "name_en": "TDS", "name_hi": None, "amount_paise": to_paise(5000)}
            ],
        )
    )
    await db.flush()

    f16 = await payroll_service.form16(db, emp.id, 2025)
    assert f16["months"] == 2
    assert f16["tds_paise"] == to_paise(10000)
    assert f16["gross_paise"] == to_paise(200000)
    assert f16["pan_masked"] == "XXXXXX234F"
    assert f16["financial_year"] == "2025-26"


async def test_form24q_quarter_summary(db: AsyncSession) -> None:
    emp = await _finalised_payslip_with_tds(db, month=4, year=2025, tds_paise=to_paise(3000))
    q1 = await payroll_service.form24q(db, 2025, 1)  # Apr-Jun 2025
    mine = next(d for d in q1["deductees"] if d["employee_id"] == str(emp.id))
    assert mine["tds_paise"] == to_paise(3000)
    assert q1["total_tds_paise"] >= to_paise(3000)
    # Q2 (Jul-Sep) has nothing for this employee.
    q2 = await payroll_service.form24q(db, 2025, 2)
    assert all(d["employee_id"] != str(emp.id) for d in q2["deductees"])


async def test_invalid_quarter_rejected(db: AsyncSession) -> None:
    with pytest.raises(ValueError, match="quarter"):
        await payroll_service.form24q(db, 2025, 5)
