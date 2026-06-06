"""Employee Self-Service (ESS) read logic (HR programme S1).

Resolves the signed-in user's own :class:`Employee` record for the ESS
profile + dashboard. Read-only: any self-edit in later phases routes through
an HR approval (HITL) gate, not direct writes here.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.employee import Department, Designation, Employee, EmployeeLicense
from app.models.hospital import Hospital
from app.services.hr_service import _license_info

_MODULES = [
    {"key": "profile", "status": "live"},
    {"key": "attendance", "status": "planned"},
    {"key": "leave", "status": "planned"},
    {"key": "payslips", "status": "planned"},
    {"key": "licenses", "status": "planned"},
    {"key": "roster", "status": "planned"},
]


async def _resolve_employee(db: AsyncSession, user_id: uuid.UUID) -> Employee | None:
    return (
        await db.execute(select(Employee).where(Employee.user_id == user_id))
    ).scalar_one_or_none()


async def get_my_profile(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Return the signed-in employee's read-only profile.

    Raises:
        LookupError: the signed-in user has no linked employee record yet.
    """
    emp = await _resolve_employee(db, user_id)
    if emp is None:
        raise LookupError("No employee profile linked to this account")

    hospital = await db.get(Hospital, emp.hospital_id)
    dept = await db.get(Department, emp.department_id) if emp.department_id else None
    desig = await db.get(Designation, emp.designation_id) if emp.designation_id else None
    lics = (
        (await db.execute(select(EmployeeLicense).where(EmployeeLicense.employee_id == emp.id)))
        .scalars()
        .all()
    )

    return {
        "id": emp.id,
        "employee_code": emp.employee_code,
        "full_name": emp.full_name,
        "employment_type": emp.employment_type.value,
        "status": emp.status.value,
        "hospital_name_en": hospital.name_en if hospital else "",
        "department_name_en": dept.name_en if dept else None,
        "designation_name_en": desig.name_en if desig else None,
        "date_of_joining": emp.date_of_joining,
        "blood_group": emp.blood_group,
        "personal_email": emp.personal_email,
        "personal_phone": emp.personal_phone,
        "licenses": [_license_info(lic) for lic in lics],
    }


async def get_dashboard(db: AsyncSession, user_id: uuid.UUID, fallback_name: str) -> dict[str, Any]:
    """ESS landing summary. Degrades gracefully when no employee is linked
    (e.g. an admin previewing the portal) — returns the module roadmap with
    zero counts rather than 404."""
    emp = await _resolve_employee(db, user_id)
    if emp is None:
        return {
            "display_name": fallback_name,
            "employee_code": None,
            "licenses_total": 0,
            "licenses_expiring": 0,
            "modules": _MODULES,
        }

    lics = (
        (await db.execute(select(EmployeeLicense).where(EmployeeLicense.employee_id == emp.id)))
        .scalars()
        .all()
    )
    infos = [_license_info(lic) for lic in lics]
    expiring = sum(
        1 for i in infos if i["days_to_expiry"] is not None and i["days_to_expiry"] <= 30
    )
    return {
        "display_name": emp.full_name,
        "employee_code": emp.employee_code,
        "licenses_total": len(infos),
        "licenses_expiring": expiring,
        "modules": _MODULES,
    }
