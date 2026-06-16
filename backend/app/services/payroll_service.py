"""Payroll business logic (HR programme S3 — payroll engine).

Owns salary structures and the monthly payroll run that consumes S2
attendance to compute loss-of-pay (LOP), prorates earnings by paid days,
applies deductions, and freezes a payslip per employee. Money is integer
paise throughout (``app.services.billing.money``). Statutory deductions
(PF/ESIC/PT/TDS) are an S4 add-on — this engine is policy-generic.

Day counting: LOP = ``absent`` attendance days in the period (calendar-day
proration). Unpaid-leave LOP + holiday/week-off awareness are refinements.
TODO(prashant): fold approved unpaid-leave days into LOP (S3.1) and inject
statutory deductions (S4).
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.attendance import AttendanceRecord, AttendanceStatus
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.payroll import (
    CalcType,
    ComponentType,
    PayrollRun,
    PayrollRunStatus,
    Payslip,
    SalaryComponent,
    SalaryStructure,
)
from app.services import statutory_service
from app.services.billing.money import apply_pct


def _audit(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    action: str,
    resource_id: uuid.UUID,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user_id,
            action=action,
            resource_type="payroll",
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


def _coerce(enum_cls, value: str, field: str):
    try:
        return enum_cls(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


# ── salary structure ──────────────────────────────────────────────────
def _component_row(c: SalaryComponent) -> dict[str, Any]:
    return {
        "id": c.id,
        "code": c.code,
        "name_en": c.name_en,
        "name_hi": c.name_hi,
        "component_type": c.component_type.value,
        "calc_type": c.calc_type.value,
        "amount_paise": c.amount_paise,
        "percent": c.percent,
        "is_taxable": c.is_taxable,
        "sequence": c.sequence,
    }


async def _structure_detail(db: AsyncSession, structure: SalaryStructure) -> dict[str, Any]:
    comps = (
        (
            await db.execute(
                select(SalaryComponent)
                .where(SalaryComponent.structure_id == structure.id)
                .order_by(SalaryComponent.sequence)
            )
        )
        .scalars()
        .all()
    )
    return {
        "id": structure.id,
        "employee_id": structure.employee_id,
        "name": structure.name,
        "ctc_monthly_paise": structure.ctc_monthly_paise,
        "effective_from": structure.effective_from,
        "is_active": structure.is_active,
        "components": [_component_row(c) for c in comps],
    }


async def create_structure(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    if not await db.get(Employee, payload.employee_id):
        raise LookupError("Employee not found")

    # Deactivate any prior active structure for this employee (one active set).
    prior = (
        (
            await db.execute(
                select(SalaryStructure).where(
                    SalaryStructure.employee_id == payload.employee_id,
                    SalaryStructure.is_active.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    for s in prior:
        s.is_active = False

    structure = SalaryStructure(
        employee_id=payload.employee_id,
        name=payload.name,
        ctc_monthly_paise=payload.ctc_monthly_paise,
        effective_from=payload.effective_from,
    )
    db.add(structure)
    await db.flush()
    for comp in payload.components:
        db.add(
            SalaryComponent(
                structure_id=structure.id,
                code=comp.code.upper(),
                name_en=comp.name_en,
                name_hi=comp.name_hi,
                component_type=_coerce(ComponentType, comp.component_type, "component_type"),
                calc_type=_coerce(CalcType, comp.calc_type, "calc_type"),
                amount_paise=comp.amount_paise,
                percent=comp.percent,
                is_taxable=comp.is_taxable,
                sequence=comp.sequence,
            )
        )
    await db.flush()
    _audit(db, user_id=actor_id, action="salary_structure.create", resource_id=structure.id)
    await db.commit()
    return await _structure_detail(db, structure)


async def get_structure(db: AsyncSession, employee_id: uuid.UUID) -> dict[str, Any]:
    structure = (
        await db.execute(
            select(SalaryStructure).where(
                SalaryStructure.employee_id == employee_id,
                SalaryStructure.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if structure is None:
        raise LookupError("No active salary structure for this employee")
    return await _structure_detail(db, structure)


# ── payroll computation ───────────────────────────────────────────────
async def _count_lop_days(db: AsyncSession, employee_id: uuid.UUID, year: int, month: int) -> int:
    start = date(year, month, 1)
    end = date(year, month, calendar.monthrange(year, month)[1])
    rows = (
        (
            await db.execute(
                select(AttendanceRecord.status).where(
                    AttendanceRecord.employee_id == employee_id,
                    AttendanceRecord.date >= start,
                    AttendanceRecord.date <= end,
                )
            )
        )
        .scalars()
        .all()
    )
    return sum(1 for s in rows if s == AttendanceStatus.absent)


def _component_amount(comp: SalaryComponent, basic_paise: int, ctc_paise: int) -> int:
    if comp.calc_type == CalcType.fixed:
        return comp.amount_paise
    if comp.calc_type == CalcType.percent_of_basic:
        return apply_pct(basic_paise, comp.percent)
    if comp.calc_type == CalcType.percent_of_ctc:
        return apply_pct(ctc_paise, comp.percent)
    return 0


async def _compute_payslip(
    db: AsyncSession, employee: Employee, structure: SalaryStructure, month: int, year: int
) -> dict[str, Any]:
    comps = (
        (
            await db.execute(
                select(SalaryComponent)
                .where(SalaryComponent.structure_id == structure.id)
                .order_by(SalaryComponent.sequence)
            )
        )
        .scalars()
        .all()
    )

    total_days = calendar.monthrange(year, month)[1]
    lop = await _count_lop_days(db, employee.id, year, month)
    paid_days = max(0, total_days - lop)

    ctc = structure.ctc_monthly_paise
    # Basic must be resolvable before percent_of_basic components.
    basic = 0
    for c in comps:
        if c.code == "BASIC" and c.component_type == ComponentType.earning:
            basic = _component_amount(c, 0, ctc)
            break

    def prorate(amount: int) -> int:
        if total_days == 0:
            return amount
        return int(round(amount * paid_days / total_days))

    earnings: list[dict[str, Any]] = []
    deductions: list[dict[str, Any]] = []
    gross = 0
    ded_total = 0
    for c in comps:
        amount = _component_amount(c, basic, ctc)
        if c.component_type == ComponentType.earning:
            prorated = prorate(amount)
            earnings.append(
                {
                    "code": c.code,
                    "name_en": c.name_en,
                    "name_hi": c.name_hi,
                    "amount_paise": prorated,
                }
            )
            gross += prorated
        else:
            deductions.append(
                {"code": c.code, "name_en": c.name_en, "name_hi": c.name_hi, "amount_paise": amount}
            )
            ded_total += amount

    # ── S4: auto-inject statutory deductions + employer contributions ──
    # Computed from the effective-dated config table (no-op when no config
    # rows exist, e.g. in unit tests). State is resolved from the work
    # location; UP (Regency's cities) has no PT, so central PF/ESIC apply.
    # TODO(prashant): a dedicated employee work-state field for multi-state PT/LWF.
    on_date = date(year, month, total_days)
    statutory_deductions, employer_contributions = await statutory_service.compute_for_payslip(
        db,
        basic_paise=basic,
        gross_paise=gross,
        state=None,
        on_date=on_date,
        # Simplified annual projection: current month's gross × 12. TDS uses
        # the employee's regime + declared deductions (S4.1).
        annual_gross_paise=gross * 12,
        tax_regime=getattr(employee, "tax_regime", "new"),
        declared_deductions_paise=getattr(employee, "declared_deductions_paise", 0),
    )
    for item in statutory_deductions:
        deductions.append(item)
        ded_total += item["amount_paise"]

    return {
        "employee_id": employee.id,
        "employee_name": employee.full_name,
        "period_month": month,
        "period_year": year,
        "total_calendar_days": total_days,
        "paid_days": float(paid_days),
        "lop_days": float(lop),
        "gross_paise": gross,
        "deductions_paise": ded_total,
        "net_paise": gross - ded_total,
        "earnings": earnings,
        "deductions": deductions,
        "employer_contributions": employer_contributions,
    }


def _run_info(run: PayrollRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "hospital_id": run.hospital_id,
        "period_month": run.period_month,
        "period_year": run.period_year,
        "status": run.status.value,
        "run_date": run.run_date,
        "gross_total_paise": run.gross_total_paise,
        "deductions_total_paise": run.deductions_total_paise,
        "net_total_paise": run.net_total_paise,
        "employee_count": run.employee_count,
    }


async def run_payroll(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    """Process a month: one payslip per employee with an active structure."""
    existing = (
        await db.execute(
            select(PayrollRun).where(
                PayrollRun.period_year == payload.period_year,
                PayrollRun.period_month == payload.period_month,
                PayrollRun.hospital_id == payload.hospital_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ValueError("Payroll already exists for this period")

    structures = (
        (await db.execute(select(SalaryStructure).where(SalaryStructure.is_active.is_(True))))
        .scalars()
        .all()
    )

    run = PayrollRun(
        hospital_id=payload.hospital_id,
        period_month=payload.period_month,
        period_year=payload.period_year,
        status=PayrollRunStatus.draft,
        run_date=datetime.now(timezone.utc),
        created_by=actor_id,
    )
    db.add(run)
    await db.flush()

    gross_total = ded_total = net_total = count = 0
    for structure in structures:
        emp = await db.get(Employee, structure.employee_id)
        if emp is None or not emp.is_active:
            continue
        if payload.hospital_id and emp.hospital_id != payload.hospital_id:
            continue
        slip = await _compute_payslip(db, emp, structure, payload.period_month, payload.period_year)
        db.add(Payslip(payroll_run_id=run.id, **slip))
        gross_total += slip["gross_paise"]
        ded_total += slip["deductions_paise"]
        net_total += slip["net_paise"]
        count += 1

    run.gross_total_paise = gross_total
    run.deductions_total_paise = ded_total
    run.net_total_paise = net_total
    run.employee_count = count
    await db.flush()
    _audit(
        db,
        user_id=actor_id,
        action="payroll.run",
        resource_id=run.id,
        metadata={
            "period": f"{payload.period_year}-{payload.period_month:02d}",
            "employees": count,
        },
    )
    await db.commit()
    return _run_info(run)


async def list_runs(db: AsyncSession) -> list[dict[str, Any]]:
    runs = (
        (
            await db.execute(
                select(PayrollRun).order_by(
                    PayrollRun.period_year.desc(), PayrollRun.period_month.desc()
                )
            )
        )
        .scalars()
        .all()
    )
    return [_run_info(r) for r in runs]


async def finalise_run(
    db: AsyncSession, run_id: uuid.UUID, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    run = await db.get(PayrollRun, run_id)
    if run is None:
        raise LookupError("Payroll run not found")
    if run.status != PayrollRunStatus.draft:
        raise ValueError("Only draft runs can be finalised")
    run.status = PayrollRunStatus.finalised
    await db.flush()
    _audit(db, user_id=actor_id, action="payroll.finalise", resource_id=run.id)

    # Notify each employee their payslip is ready (P3.S5) — same transaction.
    from app.models.employee import Employee
    from app.services.notification_service import enqueue_notification

    payslips = (
        await db.execute(select(Payslip).where(Payslip.payroll_run_id == run.id))
    ).scalars().all()
    period = f"{run.period_month:02d}/{run.period_year}"
    for ps in payslips:
        emp = await db.get(Employee, ps.employee_id)
        if emp and emp.user_id:
            enqueue_notification(
                db, user_id=emp.user_id, event_type="payslip_ready",
                title_en="Payslip ready", title_hi="वेतन पर्ची तैयार",
                message_en=f"Your payslip for {period} is now available.",
                message_hi=f"{period} के लिए आपकी वेतन पर्ची अब उपलब्ध है।",
                action_url=f"/employee/payslips/{ps.id}",
                metadata={"payslip_id": str(ps.id), "period": period},
            )

    await db.commit()
    return _run_info(run)


def _slip_summary(p: Payslip) -> dict[str, Any]:
    return {
        "id": p.id,
        "payroll_run_id": p.payroll_run_id,
        "employee_id": p.employee_id,
        "employee_name": p.employee_name,
        "period_month": p.period_month,
        "period_year": p.period_year,
        "gross_paise": p.gross_paise,
        "deductions_paise": p.deductions_paise,
        "net_paise": p.net_paise,
        "paid_days": p.paid_days,
        "lop_days": p.lop_days,
    }


def _slip_detail(p: Payslip) -> dict[str, Any]:
    out = _slip_summary(p)
    out.update(
        {
            "total_calendar_days": p.total_calendar_days,
            "earnings": p.earnings or [],
            "deductions": p.deductions or [],
            "employer_contributions": p.employer_contributions or [],
        }
    )
    return out


def _sum_by_code(payslips: list[Payslip], field: str, code: str) -> int:
    """Sum a line-item amount across payslips for a given component code."""
    total = 0
    for p in payslips:
        for item in (getattr(p, field) or []):
            if item.get("code") == code:
                total += int(item.get("amount_paise", 0))
    return total


async def statutory_summary(db: AsyncSession, run_id: uuid.UUID) -> dict[str, Any]:
    """Per-run statutory totals (employee deductions vs employer share)."""
    run = await db.get(PayrollRun, run_id)
    if run is None:
        raise LookupError("Payroll run not found")
    rows = (
        await db.execute(select(Payslip).where(Payslip.payroll_run_id == run_id))
    ).scalars().all()

    def line(code: str, name: str, er_code: str | None = None) -> dict[str, Any]:
        return {
            "code": code,
            "name_en": name,
            "employee_paise": _sum_by_code(rows, "deductions", code),
            "employer_paise": (
                _sum_by_code(rows, "employer_contributions", er_code) if er_code else 0
            ),
        }

    items = [
        line("PF", "Provident Fund", "PF_ER"),
        line("ESIC", "ESIC", "ESIC_ER"),
        line("PT", "Professional Tax"),
        line("LWF", "Labour Welfare Fund", "LWF_ER"),
    ]
    return {
        "run_id": run.id,
        "period_month": run.period_month,
        "period_year": run.period_year,
        "employee_count": len(rows),
        "items": items,
    }


def _fy_contains(fy_year: int, period_year: int, period_month: int) -> bool:
    """True if a period falls in financial year Apr ``fy_year`` – Mar ``fy_year+1``."""
    if period_year == fy_year and period_month >= 4:
        return True
    return period_year == fy_year + 1 and period_month <= 3


_QUARTER_MONTHS = {1: (4, 5, 6), 2: (7, 8, 9), 3: (10, 11, 12), 4: (1, 2, 3)}


async def _finalised_payslips(db: AsyncSession) -> list[Payslip]:
    q = select(PayrollRun.id).where(PayrollRun.status == PayrollRunStatus.finalised)
    final_ids = (await db.execute(q)).scalars().all()
    if not final_ids:
        return []
    return (
        await db.execute(select(Payslip).where(Payslip.payroll_run_id.in_(final_ids)))
    ).scalars().all()


async def form16(db: AsyncSession, employee_id: uuid.UUID, fy_year: int) -> dict[str, Any]:
    """Annual Form 16-style certificate summary for an employee over an FY.

    Aggregates finalised payslips. This is the computation/summary, not the
    official TRACES Part-A PDF (out of scope — S4.2).
    """
    from app.models.employee import Employee

    emp = await db.get(Employee, employee_id)
    if emp is None:
        raise LookupError("Employee not found")
    rows = [
        p for p in await _finalised_payslips(db)
        if p.employee_id == employee_id and _fy_contains(fy_year, p.period_year, p.period_month)
    ]
    gross = sum(p.gross_paise for p in rows)
    ded = sum(p.deductions_paise for p in rows)
    tds = _sum_by_code(rows, "deductions", "TDS")
    pf = _sum_by_code(rows, "deductions", "PF")
    return {
        "employee_id": emp.id,
        "employee_name": emp.full_name,
        "pan_masked": ("XXXXXX" + emp.pan[-4:]) if emp.pan else None,
        "financial_year": f"{fy_year}-{(fy_year + 1) % 100:02d}",
        "tax_regime": getattr(emp, "tax_regime", "new"),
        "months": len(rows),
        "gross_paise": gross,
        "deductions_paise": ded,
        "pf_paise": pf,
        "tds_paise": tds,
        "net_paise": gross - ded,
    }


async def form24q(db: AsyncSession, fy_year: int, quarter: int) -> dict[str, Any]:
    """Quarterly 24Q TDS summary (per-employee TDS for the quarter)."""
    if quarter not in _QUARTER_MONTHS:
        raise ValueError("quarter must be 1-4")
    months = _QUARTER_MONTHS[quarter]
    # Q4 (Jan-Mar) falls in the next calendar year of the FY.
    q_year = fy_year + 1 if quarter == 4 else fy_year
    rows = [
        p for p in await _finalised_payslips(db)
        if p.period_year == q_year and p.period_month in months
    ]
    by_emp: dict[str, dict[str, Any]] = {}
    for p in rows:
        e = by_emp.setdefault(
            str(p.employee_id),
            {"employee_id": str(p.employee_id), "employee_name": p.employee_name, "tds_paise": 0},
        )
        e["tds_paise"] += _sum_by_code([p], "deductions", "TDS")
    deductees = [d for d in by_emp.values() if d["tds_paise"] > 0]
    return {
        "financial_year": f"{fy_year}-{(fy_year + 1) % 100:02d}",
        "quarter": quarter,
        "total_tds_paise": sum(d["tds_paise"] for d in deductees),
        "deductees": deductees,
    }


async def get_my_form16(db: AsyncSession, user_id: uuid.UUID, fy_year: int) -> dict[str, Any]:
    emp_id = await _resolve_employee_id(db, user_id)
    return await form16(db, emp_id, fy_year)


async def generate_ecr(db: AsyncSession, run_id: uuid.UUID) -> str:
    """Build a PF ECR (Electronic Challan-cum-Return) text for the run.

    Indicative tab-delimited layout (UAN, name, gross/EPF wages, EE, ER…).
    TODO(prashant): align exactly to the EPFO Unified Portal ECR spec (S4.1).
    """
    run = await db.get(PayrollRun, run_id)
    if run is None:
        raise LookupError("Payroll run not found")
    from app.models.employee import Employee

    rows = (
        await db.execute(select(Payslip).where(Payslip.payroll_run_id == run_id))
    ).scalars().all()
    lines = ["#~UAN\tName\tGross\tEPFWages\tEE_Share\tER_Share"]
    for p in rows:
        ee = _sum_by_code([p], "deductions", "PF")
        er = _sum_by_code([p], "employer_contributions", "PF_ER")
        if ee == 0 and er == 0:
            continue
        emp = await db.get(Employee, p.employee_id)
        uan = (emp.uan if emp and emp.uan else "UNALLOTTED")
        lines.append(f"{uan}\t{p.employee_name}\t{p.gross_paise}\t{p.gross_paise}\t{ee}\t{er}")
    return "\n".join(lines) + "\n"


async def list_payslips(db: AsyncSession, run_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = (
        (
            await db.execute(
                select(Payslip)
                .where(Payslip.payroll_run_id == run_id)
                .order_by(Payslip.employee_name)
            )
        )
        .scalars()
        .all()
    )
    return [_slip_summary(p) for p in rows]


async def get_payslip(db: AsyncSession, payslip_id: uuid.UUID) -> dict[str, Any]:
    p = await db.get(Payslip, payslip_id)
    if p is None:
        raise LookupError("Payslip not found")
    return _slip_detail(p)


# ── ESS ───────────────────────────────────────────────────────────────
async def _resolve_employee_id(db: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    emp = (
        await db.execute(select(Employee.id).where(Employee.user_id == user_id))
    ).scalar_one_or_none()
    if emp is None:
        raise LookupError("No employee profile linked to this account")
    return emp


async def get_my_payslips(db: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    """Employee's payslips from FINALISED runs only."""
    emp_id = await _resolve_employee_id(db, user_id)
    final_ids = (
        (
            await db.execute(
                select(PayrollRun.id).where(PayrollRun.status == PayrollRunStatus.finalised)
            )
        )
        .scalars()
        .all()
    )
    if not final_ids:
        return []
    rows = (
        (
            await db.execute(
                select(Payslip)
                .where(
                    Payslip.employee_id == emp_id,
                    Payslip.payroll_run_id.in_(final_ids),
                )
                .order_by(Payslip.period_year.desc(), Payslip.period_month.desc())
            )
        )
        .scalars()
        .all()
    )
    return [_slip_summary(p) for p in rows]


async def get_my_payslip(
    db: AsyncSession, user_id: uuid.UUID, payslip_id: uuid.UUID
) -> dict[str, Any]:
    emp_id = await _resolve_employee_id(db, user_id)
    p = await db.get(Payslip, payslip_id)
    if p is None or p.employee_id != emp_id:
        raise LookupError("Payslip not found")
    run = await db.get(PayrollRun, p.payroll_run_id)
    if run is None or run.status == PayrollRunStatus.draft:
        raise LookupError("Payslip not available yet")
    return _slip_detail(p)
