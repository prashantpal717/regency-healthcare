"""HR programme S4 — statutory compliance tests.

Covers the table-driven statutory engine (PF/ESIC/PT via config), its
injection into payroll, and the per-run statutory summary + ECR export.
"""

from __future__ import annotations

import uuid
from datetime import date

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services.billing.money import to_paise


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def statutory_config(db: AsyncSession):
    from app.models.statutory import Statute, StatutoryConfig

    rows = [
        StatutoryConfig(
            statute=Statute.pf,
            state=None,
            label="EPF",
            params={"employee_pct": 12, "employer_pct": 12, "wage_ceiling_paise": to_paise(15000)},
            effective_from=date(2024, 4, 1),
        ),
        StatutoryConfig(
            statute=Statute.esic,
            state=None,
            label="ESIC",
            params={
                "employee_pct": 0.75,
                "employer_pct": 3.25,
                "wage_ceiling_paise": to_paise(21000),
            },
            effective_from=date(2024, 4, 1),
        ),
        StatutoryConfig(
            statute=Statute.pt,
            state="Maharashtra",
            label="PT MH",
            params={
                "slabs": [
                    {"upto_paise": to_paise(10000), "amount_paise": to_paise(175)},
                    {"upto_paise": None, "amount_paise": to_paise(200)},
                ]
            },
            effective_from=date(2024, 4, 1),
        ),
    ]
    for r in rows:
        db.add(r)
    await db.flush()
    return rows


async def test_compute_pf_capped_and_esic(statutory_config, db: AsyncSession) -> None:
    from app.services import statutory_service

    # Basic above the ₹15,000 PF ceiling → PF on ceiling only; gross ₹18k ≤ ESIC ceiling.
    ded, er = await statutory_service.compute_for_payslip(
        db,
        basic_paise=to_paise(20000),
        gross_paise=to_paise(18000),
        state=None,
        on_date=date(2026, 5, 31),
    )
    codes = {d["code"]: d["amount_paise"] for d in ded}
    assert codes["PF"] == to_paise(1800)  # 12% of ₹15,000 ceiling
    assert codes["ESIC"] == to_paise(135)  # 0.75% of ₹18,000
    er_codes = {e["code"]: e["amount_paise"] for e in er}
    assert er_codes["PF_ER"] == to_paise(1800)


async def test_esic_skipped_above_ceiling_and_pt_by_state(
    statutory_config, db: AsyncSession
) -> None:
    from app.services import statutory_service

    # Gross ₹30k > ESIC ceiling → no ESIC. Maharashtra PT applies; UP (None) does not.
    ded_mh, _ = await statutory_service.compute_for_payslip(
        db,
        basic_paise=to_paise(20000),
        gross_paise=to_paise(30000),
        state="Maharashtra",
        on_date=date(2026, 5, 31),
    )
    codes_mh = {d["code"] for d in ded_mh}
    assert "ESIC" not in codes_mh
    assert "PT" in codes_mh

    ded_up, _ = await statutory_service.compute_for_payslip(
        db,
        basic_paise=to_paise(20000),
        gross_paise=to_paise(30000),
        state=None,
        on_date=date(2026, 5, 31),
    )
    assert "PT" not in {d["code"] for d in ded_up}


async def test_statutory_injected_into_payroll_and_summary_and_ecr(
    client: httpx.AsyncClient, statutory_config, db: AsyncSession
) -> None:
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital
    from app.models.user import User, UserRole

    h = Hospital(
        name_en="S4",
        name_hi="x",
        slug=f"s4-{uuid.uuid4().hex[:8]}",
        city="Kanpur",
        phone="1",
        emergency_phone="9228052805",
        total_beds=5,
        icu_beds=1,
        established_year=2010,
    )
    db.add(h)
    await db.flush()
    pay = User(
        mobile=None,
        email=f"p-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.payroll_admin,
        is_active=True,
    )
    db.add(pay)
    await db.flush()
    emp = Employee(
        employee_code=f"S4-{uuid.uuid4().hex[:6]}",
        uan="100200300400",
        full_name="Stat Nurse",
        hospital_id=h.id,
        employment_type=EmploymentType.full_time,
        status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()

    # Earnings-only structure; PF comes from statutory config.
    await client.post(
        "/api/hr/payroll/structures",
        json={
            "employee_id": str(emp.id),
            "ctc_monthly_paise": to_paise(20000),
            "components": [
                {
                    "code": "BASIC",
                    "name_en": "Basic",
                    "component_type": "earning",
                    "calc_type": "fixed",
                    "amount_paise": to_paise(20000),
                    "sequence": 1,
                },
            ],
        },
        headers=_auth("payroll_admin", pay.id),
    )

    run = (
        await client.post(
            "/api/hr/payroll/runs",
            json={"period_month": 5, "period_year": 2099},
            headers=_auth("payroll_admin", pay.id),
        )
    ).json()
    run_id = run["id"]

    # Payslip carries statutory PF deduction + employer contribution.
    slips = (
        await client.get(
            f"/api/hr/payroll/runs/{run_id}/payslips", headers=_auth("payroll_admin", pay.id)
        )
    ).json()
    detail = (
        await client.get(
            f"/api/hr/payroll/payslips/{slips[0]['id']}", headers=_auth("payroll_admin", pay.id)
        )
    ).json()
    assert any(d["code"] == "PF" for d in detail["deductions"])
    assert any(e["code"] == "PF_ER" for e in detail["employer_contributions"])

    # Statutory summary totals.
    summ = (
        await client.get(
            f"/api/hr/payroll/runs/{run_id}/statutory", headers=_auth("payroll_admin", pay.id)
        )
    ).json()
    pf_line = next(i for i in summ["items"] if i["code"] == "PF")
    assert pf_line["employee_paise"] == to_paise(1800)
    assert pf_line["employer_paise"] == to_paise(1800)

    # ECR export carries the UAN.
    ecr = await client.get(
        f"/api/hr/payroll/runs/{run_id}/ecr", headers=_auth("payroll_admin", pay.id)
    )
    assert ecr.status_code == 200
    assert "100200300400" in ecr.text


async def test_statutory_config_listing_and_gating(
    client: httpx.AsyncClient, statutory_config
) -> None:
    r = await client.get("/api/hr/payroll/statutory-config", headers=_auth("payroll_admin"))
    assert r.status_code == 200
    assert {c["statute"] for c in r.json()} >= {"pf", "esic", "pt"}
    # hr_manager is not a payroll role.
    assert (
        await client.get("/api/hr/payroll/statutory-config", headers=_auth("hr_manager"))
    ).status_code == 403
