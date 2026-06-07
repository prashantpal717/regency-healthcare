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

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.attendance import (
    AttendanceRecordCreate,
    AttendanceRecordInfo,
    AttendanceSummary,
    ShiftAssignmentCreate,
    ShiftAssignmentInfo,
    ShiftCreate,
    ShiftSummary,
)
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
from app.schemas.leave import (
    LeaveDecision,
    LeaveRequestInfo,
    LeaveTypeCreate,
    LeaveTypeSummary,
)
from app.services import attendance_service, hr_service, leave_service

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


# ── Shifts & roster (S2) ──────────────────────────────────────────────
@router.get("/shifts", response_model=list[ShiftSummary])
async def list_shifts(
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[ShiftSummary]:
    return [ShiftSummary.model_validate(s) for s in await attendance_service.list_shifts(db)]


@router.post("/shifts", response_model=ShiftSummary, status_code=status.HTTP_201_CREATED)
async def create_shift(
    body: ShiftCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> ShiftSummary:
    data = await attendance_service.create_shift(db, body, user.user_id)
    return ShiftSummary.model_validate(data)


@router.post(
    "/shift-assignments", response_model=ShiftAssignmentInfo, status_code=status.HTTP_201_CREATED
)
async def assign_shift(
    body: ShiftAssignmentCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> ShiftAssignmentInfo:
    try:
        data = await attendance_service.assign_shift(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return ShiftAssignmentInfo.model_validate(data)


# ── Attendance (S2) ───────────────────────────────────────────────────
@router.post(
    "/attendance", response_model=AttendanceRecordInfo, status_code=status.HTTP_201_CREATED
)
async def record_attendance(
    body: AttendanceRecordCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> AttendanceRecordInfo:
    try:
        data = await attendance_service.record_attendance(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return AttendanceRecordInfo.model_validate(data)


@router.get("/attendance", response_model=AttendanceSummary)
async def employee_attendance(
    employee_id: UUID = Query(...),
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> AttendanceSummary:
    data = await attendance_service.get_attendance(
        db, employee_id=employee_id, date_from=date_from, date_to=date_to
    )
    return AttendanceSummary.model_validate(data)


# ── Leave types + approval queue (S2) ─────────────────────────────────
@router.get("/leave-types", response_model=list[LeaveTypeSummary])
async def list_leave_types(
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[LeaveTypeSummary]:
    return [LeaveTypeSummary.model_validate(t) for t in await leave_service.list_leave_types(db)]


@router.post("/leave-types", response_model=LeaveTypeSummary, status_code=status.HTTP_201_CREATED)
async def create_leave_type(
    body: LeaveTypeCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> LeaveTypeSummary:
    try:
        data = await leave_service.create_leave_type(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LeaveTypeSummary.model_validate(data)


@router.get("/leave/requests", response_model=list[LeaveRequestInfo])
async def leave_queue(
    status_filter: str | None = Query("pending", alias="status"),
    employee_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[LeaveRequestInfo]:
    try:
        data = await leave_service.list_requests(db, employee_id=employee_id, status=status_filter)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [LeaveRequestInfo.model_validate(r) for r in data]


@router.post("/leave/requests/{request_id}/decision", response_model=LeaveRequestInfo)
async def decide_leave(
    request_id: UUID,
    body: LeaveDecision,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> LeaveRequestInfo:
    try:
        data = await leave_service.decide_request(db, request_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LeaveRequestInfo.model_validate(data)
