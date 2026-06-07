"""Payroll API (HR programme S3 — payroll engine).

All routes require ``payroll_admin`` / ``finance`` / ``admin`` via
:func:`app.dependencies.get_current_payroll`. Transport only — delegates to
:mod:`app.services.payroll_service`, mapping ``ValueError`` → 400,
``LookupError`` → 404.

Endpoint catalogue
------------------
- ``POST /api/hr/payroll/structures``              — create a salary structure
- ``GET  /api/hr/payroll/structures/{employee}``   — active structure
- ``POST /api/hr/payroll/runs``                    — run a month
- ``GET  /api/hr/payroll/runs``                    — list runs
- ``POST /api/hr/payroll/runs/{id}/finalise``      — finalise (release to ESS)
- ``GET  /api/hr/payroll/runs/{id}/payslips``      — payslips in a run
- ``GET  /api/hr/payroll/payslips/{id}``           — payslip detail
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_payroll
from app.schemas.payroll import (
    Form16Info,
    Form24QInfo,
    PayrollRunInfo,
    PayrollRunRequest,
    PayslipDetail,
    PayslipSummary,
    SalaryStructureCreate,
    SalaryStructureInfo,
    StatutoryConfigInfo,
    StatutorySummary,
)
from app.services import payroll_service, statutory_service

router = APIRouter(prefix="/api/hr/payroll", tags=["payroll"])


@router.get("/ping")
async def ping(user: CurrentUser = Depends(get_current_payroll)) -> dict:
    return {"ok": True, "role": user.role}


@router.post("/structures", response_model=SalaryStructureInfo, status_code=status.HTTP_201_CREATED)
async def create_structure(
    body: SalaryStructureCreate,
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> SalaryStructureInfo:
    try:
        data = await payroll_service.create_structure(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return SalaryStructureInfo.model_validate(data)


@router.get("/structures/{employee_id}", response_model=SalaryStructureInfo)
async def get_structure(
    employee_id: UUID,
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> SalaryStructureInfo:
    try:
        data = await payroll_service.get_structure(db, employee_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return SalaryStructureInfo.model_validate(data)


@router.post("/runs", response_model=PayrollRunInfo, status_code=status.HTTP_201_CREATED)
async def run_payroll(
    body: PayrollRunRequest,
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> PayrollRunInfo:
    try:
        data = await payroll_service.run_payroll(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return PayrollRunInfo.model_validate(data)


@router.get("/runs", response_model=list[PayrollRunInfo])
async def list_runs(
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> list[PayrollRunInfo]:
    return [PayrollRunInfo.model_validate(r) for r in await payroll_service.list_runs(db)]


@router.post("/runs/{run_id}/finalise", response_model=PayrollRunInfo)
async def finalise_run(
    run_id: UUID,
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> PayrollRunInfo:
    try:
        data = await payroll_service.finalise_run(db, run_id, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return PayrollRunInfo.model_validate(data)


@router.get("/runs/{run_id}/payslips", response_model=list[PayslipSummary])
async def run_payslips(
    run_id: UUID,
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> list[PayslipSummary]:
    rows = await payroll_service.list_payslips(db, run_id)
    return [PayslipSummary.model_validate(p) for p in rows]


@router.get("/payslips/{payslip_id}", response_model=PayslipDetail)
async def payslip_detail(
    payslip_id: UUID,
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> PayslipDetail:
    try:
        data = await payroll_service.get_payslip(db, payslip_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return PayslipDetail.model_validate(data)


# ── Statutory (S4) ────────────────────────────────────────────────────
@router.get("/runs/{run_id}/statutory", response_model=StatutorySummary)
async def run_statutory(
    run_id: UUID,
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> StatutorySummary:
    try:
        data = await payroll_service.statutory_summary(db, run_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return StatutorySummary.model_validate(data)


@router.get("/runs/{run_id}/ecr", response_class=PlainTextResponse)
async def run_ecr(
    run_id: UUID,
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> PlainTextResponse:
    """PF ECR text for the run (indicative format — verify vs EPFO spec)."""
    try:
        text = await payroll_service.generate_ecr(db, run_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return PlainTextResponse(
        text, headers={"Content-Disposition": f"attachment; filename=ecr_{run_id}.txt"}
    )


@router.get("/statutory-config", response_model=list[StatutoryConfigInfo])
async def statutory_config(
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> list[StatutoryConfigInfo]:
    rows = await statutory_service.list_configs(db)
    return [StatutoryConfigInfo.model_validate(r) for r in rows]


# ── TDS — Form 16 / 24Q (S4.1) ────────────────────────────────────────
@router.get("/form16/{employee_id}", response_model=Form16Info)
async def employee_form16(
    employee_id: UUID,
    year: int,
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> Form16Info:
    """Form 16 certificate summary for an employee for FY starting ``year``."""
    try:
        data = await payroll_service.form16(db, employee_id, year)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Form16Info.model_validate(data)


@router.get("/24q", response_model=Form24QInfo)
async def form_24q(
    year: int,
    quarter: int,
    user: CurrentUser = Depends(get_current_payroll),
    db: AsyncSession = Depends(get_db),
) -> Form24QInfo:
    """Quarterly 24Q TDS summary for FY starting ``year``, quarter 1-4."""
    try:
        data = await payroll_service.form24q(db, year, quarter)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return Form24QInfo.model_validate(data)
