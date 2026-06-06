"""Employee Self-Service (ESS) API (HR programme S1).

Routes require an internal staff identity via
:func:`app.dependencies.get_current_employee` (employee / hr_manager /
payroll_admin / admin). Read-only in S1.

Endpoint catalogue
------------------
- ``GET /api/employee/me/dashboard`` — ESS landing summary
- ``GET /api/employee/me/profile``   — the signed-in employee's profile
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_employee
from app.schemas.employee import EmployeeDashboard, MyProfile
from app.services import employee_service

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
