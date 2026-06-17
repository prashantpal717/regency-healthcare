"""Employee Self-Service (ESS) API (HR programme S1).

Routes require an internal staff identity via
:func:`app.dependencies.get_current_employee` (employee / hr_manager /
payroll_admin / admin). Read-only in S1.

Endpoint catalogue
------------------
- ``GET  /api/employee/me/dashboard``       — ESS landing summary
- ``GET  /api/employee/me/profile``         — the signed-in employee's profile
- ``GET  /api/employee/me/attendance``      — my attendance (date range)
- ``GET  /api/employee/me/roster``          — my upcoming shift assignments
- ``GET  /api/employee/me/leave/balances``  — my leave balances
- ``GET  /api/employee/me/leave/requests``  — my leave requests
- ``POST /api/employee/me/leave/requests``  — apply for leave
- ``POST /api/employee/me/leave/requests/{id}/cancel`` — cancel my pending request
- ``GET  /api/employee/me/credentialing`` — my credentialing status (P3.S1)
- ``GET  /api/employee/me/privileges``    — my clinical privilege grants (P3.S1)
- ``GET  /api/employee/me/oncall``        — my on-call rota (P3.S3)
- ``GET  /api/employee/me/cme``           — my CME credit summary (P3.S3)
- ``GET  /api/employee/me/locum``         — my locum engagements (P3.S4)
- ``GET  /api/employee/me/notifications``  — my in-app notifications (P3.S5)
- ``POST /api/employee/me/notifications/{id}/read`` — mark one read
- ``POST /api/employee/me/notifications/read-all``  — mark all read
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_employee
from app.schemas.attendance import AttendanceSummary, ShiftAssignmentInfo
from app.schemas.credentialing import CredentialingInfo, GrantInfo
from app.schemas.duty import CmeSummary, OnCallInfo
from app.schemas.employee import EmployeeDashboard, MyProfile
from app.schemas.leave import LeaveApply, LeaveBalanceInfo, LeaveRequestInfo
from app.schemas.locum import EngagementInfo
from app.schemas.payroll import Form16Info, PayslipDetail, PayslipSummary
from app.services import (
    attendance_service,
    cme_service,
    credentialing_service,
    employee_service,
    leave_service,
    locum_service,
    notification_service,
    oncall_service,
    payroll_service,
    statutory_export_service,
)

router = APIRouter(prefix="/api/employee", tags=["employee"])


@router.get("/me/dashboard", response_model=EmployeeDashboard)
async def my_dashboard(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> EmployeeDashboard:
    """ESS landing summary. Degrades gracefully if no employee is linked."""
    data = await employee_service.get_dashboard(db, user.user_id, fallback_name=user.role)
    return EmployeeDashboard.model_validate(data)


@router.get("/me/profile", response_model=MyProfile)
async def my_profile(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> MyProfile:
    """The signed-in employee's read-only personal profile."""
    try:
        data = await employee_service.get_my_profile(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return MyProfile.model_validate(data)


# ── Attendance & roster (S2) ──────────────────────────────────────────
@router.get("/me/attendance", response_model=AttendanceSummary)
async def my_attendance(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> AttendanceSummary:
    try:
        data = await attendance_service.get_my_attendance(db, user.user_id, date_from, date_to)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return AttendanceSummary.model_validate(data)


@router.get("/me/roster", response_model=list[ShiftAssignmentInfo])
async def my_roster(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> list[ShiftAssignmentInfo]:
    try:
        data = await attendance_service.get_my_roster(db, user.user_id, date_from, date_to)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [ShiftAssignmentInfo.model_validate(r) for r in data]


# ── Leave (S2) ────────────────────────────────────────────────────────
@router.get("/me/leave/balances", response_model=list[LeaveBalanceInfo])
async def my_leave_balances(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> list[LeaveBalanceInfo]:
    try:
        data = await leave_service.get_my_balances(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [LeaveBalanceInfo.model_validate(b) for b in data]


@router.get("/me/leave/requests", response_model=list[LeaveRequestInfo])
async def my_leave_requests(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> list[LeaveRequestInfo]:
    try:
        data = await leave_service.get_my_requests(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [LeaveRequestInfo.model_validate(r) for r in data]


@router.post(
    "/me/leave/requests", response_model=LeaveRequestInfo, status_code=status.HTTP_201_CREATED
)
async def apply_leave(
    body: LeaveApply,
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> LeaveRequestInfo:
    try:
        data = await leave_service.apply_leave(db, user.user_id, body)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LeaveRequestInfo.model_validate(data)


@router.post("/me/leave/requests/{request_id}/cancel", response_model=LeaveRequestInfo)
async def cancel_leave(
    request_id: str,
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> LeaveRequestInfo:
    from uuid import UUID

    try:
        data = await leave_service.cancel_request(db, UUID(request_id), user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LeaveRequestInfo.model_validate(data)


# ── Payslips (S3) ─────────────────────────────────────────────────────
@router.get("/me/payslips", response_model=list[PayslipSummary])
async def my_payslips(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> list[PayslipSummary]:
    """The employee's payslips from finalised payroll runs only."""
    try:
        data = await payroll_service.get_my_payslips(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [PayslipSummary.model_validate(p) for p in data]


@router.get("/me/payslips/{payslip_id}", response_model=PayslipDetail)
async def my_payslip(
    payslip_id: str,
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> PayslipDetail:
    from uuid import UUID

    try:
        data = await payroll_service.get_my_payslip(db, user.user_id, UUID(payslip_id))
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return PayslipDetail.model_validate(data)


@router.get("/me/form16", response_model=Form16Info)
async def my_form16(
    year: int,
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> Form16Info:
    """The signed-in employee's Form 16 summary for FY starting ``year``."""
    try:
        data = await payroll_service.get_my_form16(db, user.user_id, year)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Form16Info.model_validate(data)


# ── Credentialing & privileges (P3.S1) ────────────────────────────────
@router.get("/me/credentialing", response_model=CredentialingInfo | None)
async def my_credentialing(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> CredentialingInfo | None:
    """The signed-in clinician's latest credentialing record (``null`` if none)."""
    try:
        data = await credentialing_service.get_my_credentialing(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return CredentialingInfo.model_validate(data) if data else None


@router.get("/me/privileges", response_model=list[GrantInfo])
async def my_privileges(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> list[GrantInfo]:
    """The signed-in clinician's clinical privilege grants (all statuses)."""
    try:
        data = await credentialing_service.get_my_privileges(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [GrantInfo.model_validate(g) for g in data]


# ── On-call & CME (P3.S3) ─────────────────────────────────────────────
@router.get("/me/oncall", response_model=list[OnCallInfo])
async def my_oncall(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> list[OnCallInfo]:
    """The signed-in clinician's upcoming on-call slots."""
    try:
        data = await oncall_service.get_my_oncall(db, user.user_id, date_from, date_to)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [OnCallInfo.model_validate(o) for o in data]


@router.get("/me/cme", response_model=CmeSummary)
async def my_cme(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> CmeSummary:
    """The signed-in clinician's CME credit summary vs the renewal target."""
    try:
        data = await cme_service.get_my_summary(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return CmeSummary.model_validate(data)


@router.get("/me/locum", response_model=list[EngagementInfo])
async def my_locum(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> list[EngagementInfo]:
    """The signed-in clinician's locum engagements (if any)."""
    try:
        data = await locum_service.get_my_engagements(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [EngagementInfo.model_validate(e) for e in data]


# ── Notifications (P3.S5) — JWT-resolved, no userId in the path ────────
@router.get("/me/notifications")
async def my_notifications(
    read: bool | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """The signed-in staff member's in-app notifications (HR alerts + events)."""
    return await notification_service.get_notifications(
        user.user_id, db, read=read, page=page, size=size
    )


@router.post("/me/notifications/{notification_id}/read")
async def mark_my_notification_read(
    notification_id: UUID,
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ok = await notification_service.mark_read(notification_id, user.user_id, db)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    return {"ok": True}


@router.post("/me/notifications/read-all")
async def mark_all_my_notifications_read(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> dict:
    updated = await notification_service.mark_all_read(user.user_id, db)
    return {"updated": updated}


@router.get("/me/form16/partb", response_class=PlainTextResponse)
async def my_form16_part_b(
    year: int,
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> PlainTextResponse:
    """The signed-in employee's Form 16 Part-B computation sheet (download)."""
    try:
        text = await statutory_export_service.my_form16_part_b(db, user.user_id, year)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return PlainTextResponse(
        text, headers={"Content-Disposition": f"attachment; filename=form16_partb_{year}.txt"}
    )
