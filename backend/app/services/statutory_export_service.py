"""Statutory filing exporters (HR programme S4.2).

Generates spec-shaped statutory return artifacts from finalised payroll:
PF ECR (EPFO v2.0 layout), ESIC contribution CSV, 24Q Annexure-II CSV, and a
Form 16 Part-B computation sheet. Money is rendered in whole **rupees** (the
filing formats use rupees, not paise).

⚠️ These are spec-*shaped* text/CSV files for review — run them through the
official **NSDL FVU / EPFO / ESIC** validators before filing. Form 16 Part-A
(TRACES) is issued by the portal and is out of scope.
TODO(prashant): validator-certified FVU/TRACES outputs (S4.3 if needed).
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.employee import Employee
from app.models.payroll import PayrollRun, Payslip
from app.services import payroll_service, statutory_service


def _rupees(paise: int) -> int:
    """Whole rupees (statutory files don't carry paise)."""
    return int(round(paise / 100))


def _basic_of(p: Payslip) -> int:
    for e in (p.earnings or []):
        if e.get("code") == "BASIC":
            return int(e.get("amount_paise", 0))
    return 0


async def _run_payslips(db: AsyncSession, run_id: uuid.UUID) -> tuple[PayrollRun, list[Payslip]]:
    run = await db.get(PayrollRun, run_id)
    if run is None:
        raise LookupError("Payroll run not found")
    rows = (
        await db.execute(select(Payslip).where(Payslip.payroll_run_id == run_id))
    ).scalars().all()
    return run, rows


# ── PF ECR (EPFO Unified Portal v2.0) ─────────────────────────────────
async def pf_ecr(db: AsyncSession, run_id: uuid.UUID) -> str:
    """ECR v2.0 ``#~#~``-delimited lines. EPF/EPS/EDLI wages derive from the
    stored employee PF (12% of the PF wage)."""
    run, rows = await _run_payslips(db, run_id)
    lines: list[str] = []
    for p in rows:
        ee = payroll_service._sum_by_code([p], "deductions", "PF")
        er = payroll_service._sum_by_code([p], "employer_contributions", "PF_ER")
        if ee == 0 and er == 0:
            continue
        pf_wage = int(round(ee / 0.12)) if ee else _basic_of(p)
        eps = statutory_service.apply_pct(pf_wage, 8.33)
        epf_eps_diff = max(0, er - eps)
        emp = await db.get(Employee, p.employee_id)
        uan = emp.uan if emp and emp.uan else "000000000000"
        fields = [
            uan, p.employee_name,
            _rupees(p.gross_paise), _rupees(pf_wage), _rupees(pf_wage), _rupees(pf_wage),
            _rupees(ee), _rupees(eps), _rupees(epf_eps_diff),
            int(p.lop_days), 0,
        ]
        lines.append("#~#~".join(str(f) for f in fields))
    header = f"# EPFO ECR v2.0 — {run.period_month:02d}/{run.period_year} — VERIFY via EPFO portal"
    return header + "\n" + "\n".join(lines) + "\n"


# ── ESIC contribution return (CSV) ────────────────────────────────────
async def esic_csv(db: AsyncSession, run_id: uuid.UUID) -> str:
    _run, rows = await _run_payslips(db, run_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        ["IP Number", "IP Name", "No of Days", "Total Monthly Wages",
         "Reason Code", "Last Working Day"]
    )
    for p in rows:
        if payroll_service._sum_by_code([p], "deductions", "ESIC") == 0:
            continue
        emp = await db.get(Employee, p.employee_id)
        ip = emp.esic_number if emp and emp.esic_number else ""
        w.writerow([ip, p.employee_name, int(p.paid_days), _rupees(p.gross_paise), 0, ""])
    return buf.getvalue()


# ── 24Q Annexure-II (deductee-wise, CSV) ──────────────────────────────
async def tds_24q_csv(db: AsyncSession, fy_year: int, quarter: int) -> str:
    if quarter not in payroll_service._QUARTER_MONTHS:
        raise ValueError("quarter must be 1-4")
    months = payroll_service._QUARTER_MONTHS[quarter]
    q_year = fy_year + 1 if quarter == 4 else fy_year
    rows = [
        p for p in await payroll_service._finalised_payslips(db)
        if p.period_year == q_year and p.period_month in months
    ]
    # Aggregate per employee.
    agg: dict[uuid.UUID, dict[str, int]] = {}
    for p in rows:
        a = agg.setdefault(p.employee_id, {"gross": 0, "ded": 0, "tds": 0})
        a["gross"] += p.gross_paise
        a["ded"] += p.deductions_paise
        a["tds"] += payroll_service._sum_by_code([p], "deductions", "TDS")

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["PAN", "Deductee Name", "Amount Paid", "Total Deductions", "TDS Deducted"])
    for emp_id, a in agg.items():
        if a["tds"] == 0:
            continue
        emp = await db.get(Employee, emp_id)
        pan = ("XXXXXX" + emp.pan[-4:]) if emp and emp.pan else "PANNOTAVBL"
        name = emp.full_name if emp else ""
        w.writerow([pan, name, _rupees(a["gross"]), _rupees(a["ded"]), _rupees(a["tds"])])
    return buf.getvalue()


# ── Form 16 Part B (computation sheet, text) ──────────────────────────
async def form16_part_b(db: AsyncSession, employee_id: uuid.UUID, fy_year: int) -> str:
    f16 = await payroll_service.form16(db, employee_id, fy_year)
    on_date = date(fy_year + 1, 3, 31)
    tds_cfg = await statutory_service._active_config(
        db, statutory_service.Statute.tds, None, on_date
    )
    regime = f16["tax_regime"]
    std = 0
    if tds_cfg:
        rp = tds_cfg.params.get(regime) or {}
        std = int(rp.get("std_deduction_paise", 0))
    taxable = max(0, f16["gross_paise"] - std)

    lines = [
        "FORM 16 — PART B (computation summary)  [VERIFY / not a TRACES Part-A certificate]",
        f"Employee : {f16['employee_name']}    PAN: {f16['pan_masked'] or '-'}",
        f"Financial Year : {f16['financial_year']}    Regime: {regime.upper()}",
        "-" * 56,
        f"Gross salary paid          : Rs {_rupees(f16['gross_paise']):>12,}",
        f"Less: Standard deduction   : Rs {_rupees(std):>12,}",
        f"Taxable income (approx)    : Rs {_rupees(taxable):>12,}",
        f"PF (employee)              : Rs {_rupees(f16['pf_paise']):>12,}",
        f"TDS deducted               : Rs {_rupees(f16['tds_paise']):>12,}",
        f"Net paid                   : Rs {_rupees(f16['net_paise']):>12,}",
    ]
    return "\n".join(lines) + "\n"


async def my_form16_part_b(db: AsyncSession, user_id: uuid.UUID, fy_year: int) -> str:
    emp_id = await payroll_service._resolve_employee_id(db, user_id)
    return await form16_part_b(db, emp_id, fy_year)
