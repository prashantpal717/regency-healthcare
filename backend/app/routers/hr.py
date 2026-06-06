"""HR admin API (HR programme S1 — Employee Master).

All routes require the ``hr_manager`` or ``admin`` role
(:func:`app.dependencies.get_current_hr`). Transport only — validates input,
delegates to :mod:`app.services.hr_service`, maps domain errors to HTTP:
``ValueError`` → 400, ``PermissionError`` → 403, ``LookupError`` → 404.

Endpoint catalogue
------------------
- ``GET  /api/hr/employees``        — directory (filter + paginate)
- ``POST /api/hr/employees``        — onboard a new employee
- ``GET  /api/hr/employees/{id}``   — full personal file (masked PII)
- ``PATCH /api/hr/employees/{id}``  — partial update
- ``GET  /api/hr/departments``      — list (optional hospital filter)
- ``POST /api/hr/departments``      — create
- ``GET  /api/hr/designations``     — list
- ``POST /api/hr/designations``     — create
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.employee import (
    DepartmentCreate,
    DepartmentSummary,
    DesignationCreate,
    DesignationSummary,
    EmployeeCreate,
    EmployeeDetail,
    EmployeeListResponse,
    EmployeeUpdate,
)
from app.services import hr_service

router = APIRouter(prefix="/api/hr", tags=["hr"])


@router.get("/ping")
async def ping(user: CurrentUser = Depends(get_current_hr)) -> dict:
    """Health / role-gate check — returns the authenticated user's role."""
    return {"ok": True, "role": user.role}


# ── Employees ─────────────────────────────────────────────────────────
@router.get("/employees", response_model=EmployeeListResponse)
async def list_employees(
    hospital_id: UUID | None = Query(None),
    department_id: UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    q: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> EmployeeListResponse:
    try:
        data = await hr_service.list_employees(
            db,
            hospital_id=hospital_id,
            department_id=department_id,
            status=status_filter,
            q=q,
            page=page,
            size=size,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return EmployeeListResponse.model_validate(data)


@router.post("/employees", response_model=EmployeeDetail, status_code=status.HTTP_201_CREATED)
async def create_employee(
    body: EmployeeCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> EmployeeDetail:
    try:
        data = await hr_service.create_employee(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return EmployeeDetail.model_validate(data)


@router.get("/employees/{employee_id}", response_model=EmployeeDetail)
async def get_employee(
    employee_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> EmployeeDetail:
    try:
        data = await hr_service.get_employee(db, employee_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return EmployeeDetail.model_validate(data)


@router.patch("/employees/{employee_id}", response_model=EmployeeDetail)
async def update_employee(
    employee_id: UUID,
    body: EmployeeUpdate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> EmployeeDetail:
    try:
        data = await hr_service.update_employee(db, employee_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return EmployeeDetail.model_validate(data)


# ── Departments ───────────────────────────────────────────────────────
@router.get("/departments", response_model=list[DepartmentSummary])
async def list_departments(
    hospital_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[DepartmentSummary]:
    rows = await hr_service.list_departments(db, hospital_id)
    return [DepartmentSummary.model_validate(r) for r in rows]


@router.post("/departments", response_model=DepartmentSummary, status_code=status.HTTP_201_CREATED)
async def create_department(
    body: DepartmentCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> DepartmentSummary:
    try:
        data = await hr_service.create_department(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return DepartmentSummary.model_validate(data)


# ── Designations ──────────────────────────────────────────────────────
@router.get("/designations", response_model=list[DesignationSummary])
async def list_designations(
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[DesignationSummary]:
    rows = await hr_service.list_designations(db)
    return [DesignationSummary.model_validate(r) for r in rows]


@router.post(
    "/designations",
    response_model=DesignationSummary,
    status_code=status.HTTP_201_CREATED,
)
async def create_designation(
    body: DesignationCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> DesignationSummary:
    data = await hr_service.create_designation(db, body, user.user_id)
    return DesignationSummary.model_validate(data)
