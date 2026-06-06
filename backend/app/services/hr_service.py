"""HR admin business logic (HR programme S1 — Employee Master).

Owns the employee lifecycle (create / read / list / update), org structure
(departments, designations), and writes an append-only :class:`AuditLog`
row for every mutation (HR data is in scope for DPDP audit per root
``CLAUDE.md`` hard rule #4). UUIDs only in audit metadata — never PII.

Statutory identifiers are minimised on write: full Aadhaar/bank numbers are
reduced to their last four digits before persistence, and PAN is masked on
read. See ``app.models.employee`` for the DPDP rationale.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.employee import (
    Department,
    Designation,
    Employee,
    EmployeeStatus,
    EmploymentType,
)
from app.models.hospital import Hospital
from app.models.patient import Gender


# ── helpers ───────────────────────────────────────────────────────────
def _write_audit(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    action: str,
    resource_id: uuid.UUID,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Append-only audit row for an HR mutation. Committed in the caller's txn."""
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user_id,
            action=action,
            resource_type="employee",
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


def _mask_tail(value: str | None, keep: int = 4) -> str | None:
    """Mask all but the last ``keep`` chars of a value (e.g. PAN)."""
    if not value:
        return None
    if len(value) <= keep:
        return value
    return "X" * (len(value) - keep) + value[-keep:]


def _last4(value: str | None) -> str | None:
    """Return the last four digits of a free-form identifier, else None."""
    if not value:
        return None
    digits = "".join(ch for ch in value if ch.isalnum())
    return digits[-4:] if digits else None


def _coerce_enum(enum_cls, value: str, field: str):
    try:
        return enum_cls(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def _days_to_expiry(expires_on: date | None) -> int | None:
    if expires_on is None:
        return None
    return (expires_on - date.today()).days


# ── serialisers ───────────────────────────────────────────────────────
def _summary(
    emp: Employee,
    hospital: Hospital | None,
    dept: Department | None,
    desig: Designation | None,
) -> dict[str, Any]:
    return {
        "id": emp.id,
        "employee_code": emp.employee_code,
        "full_name": emp.full_name,
        "employment_type": emp.employment_type.value,
        "status": emp.status.value,
        "is_active": emp.is_active,
        "hospital_id": emp.hospital_id,
        "hospital_name_en": hospital.name_en if hospital else "",
        "department_id": emp.department_id,
        "department_name_en": dept.name_en if dept else None,
        "designation_id": emp.designation_id,
        "designation_name_en": desig.name_en if desig else None,
        "date_of_joining": emp.date_of_joining,
    }


def _license_info(lic) -> dict[str, Any]:
    return {
        "id": lic.id,
        "license_type": lic.license_type.value,
        "license_number": lic.license_number,
        "issuing_authority": lic.issuing_authority,
        "issued_on": lic.issued_on,
        "expires_on": lic.expires_on,
        "status": lic.status.value,
        "days_to_expiry": _days_to_expiry(lic.expires_on),
    }


async def _detail(db: AsyncSession, emp: Employee) -> dict[str, Any]:
    """Assemble the full (masked) employee detail with related rows."""
    hospital = await db.get(Hospital, emp.hospital_id)
    dept = await db.get(Department, emp.department_id) if emp.department_id else None
    desig = await db.get(Designation, emp.designation_id) if emp.designation_id else None
    manager = (
        await db.get(Employee, emp.reporting_manager_id)
        if emp.reporting_manager_id
        else None
    )

    from app.models.employee import EmployeeDocument, EmployeeLicense

    docs = (
        (await db.execute(select(EmployeeDocument).where(EmployeeDocument.employee_id == emp.id)))
        .scalars()
        .all()
    )
    lics = (
        (await db.execute(select(EmployeeLicense).where(EmployeeLicense.employee_id == emp.id)))
        .scalars()
        .all()
    )

    out = _summary(emp, hospital, dept, desig)
    out.update(
        {
            "user_id": emp.user_id,
            "doctor_id": emp.doctor_id,
            "date_of_birth": emp.date_of_birth,
            "gender": emp.gender.value if emp.gender else None,
            "blood_group": emp.blood_group,
            "personal_email": emp.personal_email,
            "personal_phone": emp.personal_phone,
            "emergency_contact": emp.emergency_contact,
            "reporting_manager_id": emp.reporting_manager_id,
            "reporting_manager_name": manager.full_name if manager else None,
            "date_of_exit": emp.date_of_exit,
            "qualifications": emp.qualifications or [],
            "uan": emp.uan,
            "esic_number": emp.esic_number,
            "pan_masked": _mask_tail(emp.pan),
            "aadhaar_masked": (
                "XXXX-XXXX-" + emp.aadhaar_last4 if emp.aadhaar_last4 else None
            ),
            "bank_account_masked": (
                "XXXX" + emp.bank_account_last4 if emp.bank_account_last4 else None
            ),
            "bank_ifsc": emp.bank_ifsc,
            "bank_name": emp.bank_name,
            "immunizations": emp.immunizations or [],
            "last_health_check": emp.last_health_check,
            "documents": [
                {
                    "id": d.id,
                    "doc_type": d.doc_type,
                    "title": d.title,
                    "file_url": d.file_url,
                    "is_verified": d.is_verified,
                }
                for d in docs
            ],
            "licenses": [_license_info(lic) for lic in lics],
        }
    )
    return out


async def _next_employee_code(db: AsyncSession) -> str:
    """Generate the next ``REG-NNNN`` code (count-based, gap-tolerant)."""
    total = (await db.execute(select(func.count(Employee.id)))).scalar_one()
    return f"REG-{total + 1:04d}"


# ── departments / designations ────────────────────────────────────────
async def list_departments(
    db: AsyncSession, hospital_id: uuid.UUID | None = None
) -> list[dict[str, Any]]:
    q = select(Department).where(Department.is_active.is_(True))
    if hospital_id:
        q = q.where(Department.hospital_id == hospital_id)
    q = q.order_by(Department.name_en)
    rows = (await db.execute(q)).scalars().all()
    return [
        {
            "id": d.id,
            "hospital_id": d.hospital_id,
            "name_en": d.name_en,
            "name_hi": d.name_hi,
            "code": d.code,
            "is_active": d.is_active,
        }
        for d in rows
    ]


async def create_department(
    db: AsyncSession, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    if not await db.get(Hospital, payload.hospital_id):
        raise LookupError("Hospital not found")
    dept = Department(
        hospital_id=payload.hospital_id,
        name_en=payload.name_en,
        name_hi=payload.name_hi,
        code=payload.code,
    )
    db.add(dept)
    await db.flush()
    _write_audit(db, user_id=actor_id, action="department.create", resource_id=dept.id)
    await db.commit()
    return {
        "id": dept.id,
        "hospital_id": dept.hospital_id,
        "name_en": dept.name_en,
        "name_hi": dept.name_hi,
        "code": dept.code,
        "is_active": dept.is_active,
    }


def _designation_row(d: Designation) -> dict[str, Any]:
    return {
        "id": d.id,
        "name_en": d.name_en,
        "name_hi": d.name_hi,
        "grade": d.grade,
        "is_active": d.is_active,
    }


async def list_designations(db: AsyncSession) -> list[dict[str, Any]]:
    q = select(Designation).where(Designation.is_active.is_(True)).order_by(Designation.name_en)
    rows = (await db.execute(q)).scalars().all()
    return [_designation_row(d) for d in rows]


async def create_designation(
    db: AsyncSession, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    desig = Designation(name_en=payload.name_en, name_hi=payload.name_hi, grade=payload.grade)
    db.add(desig)
    await db.flush()
    await db.commit()
    return _designation_row(desig)


# ── employees ─────────────────────────────────────────────────────────
async def list_employees(
    db: AsyncSession,
    *,
    hospital_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    status: str | None = None,
    q: str | None = None,
    page: int = 1,
    size: int = 20,
) -> dict[str, Any]:
    query = select(Employee)
    if hospital_id:
        query = query.where(Employee.hospital_id == hospital_id)
    if department_id:
        query = query.where(Employee.department_id == department_id)
    if status:
        query = query.where(Employee.status == _coerce_enum(EmployeeStatus, status, "status"))
    if q:
        like = f"%{q.strip()}%"
        query = query.where(or_(Employee.full_name.ilike(like), Employee.employee_code.ilike(like)))

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    page_q = query.order_by(Employee.employee_code).offset((page - 1) * size).limit(size)
    rows = (await db.execute(page_q)).scalars().all()

    # Batch-resolve the denormalised names.
    items: list[dict[str, Any]] = []
    for emp in rows:
        hospital = await db.get(Hospital, emp.hospital_id)
        dept = await db.get(Department, emp.department_id) if emp.department_id else None
        desig = await db.get(Designation, emp.designation_id) if emp.designation_id else None
        items.append(_summary(emp, hospital, dept, desig))
    return {"items": items, "total": total, "page": page, "size": size}


async def get_employee(db: AsyncSession, employee_id: uuid.UUID) -> dict[str, Any]:
    emp = await db.get(Employee, employee_id)
    if emp is None:
        raise LookupError("Employee not found")
    return await _detail(db, emp)


async def create_employee(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    if not await db.get(Hospital, payload.hospital_id):
        raise LookupError("Hospital not found")
    emp_type = _coerce_enum(EmploymentType, payload.employment_type, "employment_type")
    status = _coerce_enum(EmployeeStatus, payload.status, "status")
    gender = _coerce_enum(Gender, payload.gender, "gender") if payload.gender else None

    code = payload.employee_code or await _next_employee_code(db)
    existing = (
        await db.execute(select(Employee).where(Employee.employee_code == code))
    ).scalar_one_or_none()
    if existing is not None:
        raise ValueError(f"Employee code {code!r} already in use")

    emp = Employee(
        employee_code=code,
        user_id=payload.user_id,
        doctor_id=payload.doctor_id,
        full_name=payload.full_name,
        date_of_birth=payload.date_of_birth,
        gender=gender,
        blood_group=payload.blood_group,
        personal_email=payload.personal_email,
        personal_phone=payload.personal_phone,
        emergency_contact=payload.emergency_contact,
        hospital_id=payload.hospital_id,
        department_id=payload.department_id,
        designation_id=payload.designation_id,
        reporting_manager_id=payload.reporting_manager_id,
        employment_type=emp_type,
        status=status,
        date_of_joining=payload.date_of_joining,
        qualifications=payload.qualifications or [],
        uan=payload.uan,
        esic_number=payload.esic_number,
        pan=(payload.pan.upper() if payload.pan else None),
        aadhaar_last4=_last4(payload.aadhaar),       # full number never stored
        bank_account_last4=_last4(payload.bank_account),
        bank_ifsc=payload.bank_ifsc,
        bank_name=payload.bank_name,
        immunizations=payload.immunizations or [],
        last_health_check=payload.last_health_check,
    )
    db.add(emp)
    await db.flush()
    _write_audit(
        db,
        user_id=actor_id,
        action="employee.create",
        resource_id=emp.id,
        metadata={"employee_code": emp.employee_code},
    )
    await db.commit()
    return await _detail(db, emp)


async def update_employee(
    db: AsyncSession, employee_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    emp = await db.get(Employee, employee_id)
    if emp is None:
        raise LookupError("Employee not found")

    data = payload.model_dump(exclude_unset=True)
    if data.get("employment_type") is not None:
        emp.employment_type = _coerce_enum(
            EmploymentType, data.pop("employment_type"), "employment_type"
        )
    if "status" in data and data["status"] is not None:
        emp.status = _coerce_enum(EmployeeStatus, data.pop("status"), "status")

    for field, value in data.items():
        setattr(emp, field, value)

    await db.flush()
    _write_audit(
        db,
        user_id=actor_id,
        action="employee.update",
        resource_id=emp.id,
        metadata={"fields": sorted(payload.model_dump(exclude_unset=True).keys())},
    )
    await db.commit()
    return await _detail(db, emp)
