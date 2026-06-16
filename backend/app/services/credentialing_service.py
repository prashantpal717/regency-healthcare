"""Credentialing & Privileging business logic (HR programme P3.S1 — moat).

Owns the NABH credentialing/privileging workflow:

* **Catalogue** — list / create grantable :class:`ClinicalPrivilege` rows.
* **Credentialing** — open a clinician's dossier, then *verify* or *reject*
  it (the human sign-off). A ``verified`` record gates privilege grants.
* **Privileging** — *request* a privilege, then *grant* / *deny* / *revoke*
  it. A grant is only permitted when the clinician holds a **current**
  ``verified`` credentialing record — privileges are never auto-granted
  (root ``CLAUDE.md`` rule #2, HITL).

Every mutation writes an append-only :class:`AuditLog` row (DPDP, rule #4).
Vendor-agnostic: raises ``ValueError`` / ``LookupError`` for the router to
map to HTTP — no FastAPI imports here (services ``CLAUDE.md`` invariant #1).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.credentialing import (
    ClinicalPrivilege,
    CredentialingRecord,
    CredentialingStatus,
    GrantStatus,
    PrivilegeCategory,
    PrivilegeGrant,
)
from app.models.employee import Employee


# ── helpers ───────────────────────────────────────────────────────────
def _write_audit(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: uuid.UUID,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Append-only audit row for a credentialing mutation (caller commits)."""
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


def _coerce_enum(enum_cls, value: str, field: str):
    try:
        return enum_cls(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def _days_to(expiry: date | None) -> int | None:
    return None if expiry is None else (expiry - date.today()).days


def _add_months(start: date, months: int) -> date:
    """Add whole months to a date, clamping the day to the target month's end."""
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    # Days in the target month (clamps e.g. Jan-31 + 1mo → Feb-28/29).
    if month == 12:
        days_in_month = 31
    else:
        days_in_month = (date(year, month + 1, 1) - date(year, month, 1)).days
    return date(year, month, min(start.day, days_in_month))


async def _resolve_employee_by_user(db: AsyncSession, user_id: uuid.UUID) -> Employee | None:
    return (
        await db.execute(select(Employee).where(Employee.user_id == user_id))
    ).scalar_one_or_none()


# ── serialisers ───────────────────────────────────────────────────────
def _privilege_row(p: ClinicalPrivilege) -> dict[str, Any]:
    return {
        "id": p.id,
        "code": p.code,
        "name_en": p.name_en,
        "name_hi": p.name_hi,
        "category": p.category.value,
        "description": p.description,
        "department_id": p.department_id,
        "specialty_id": p.specialty_id,
        "is_active": p.is_active,
    }


def _record_info(rec: CredentialingRecord, emp: Employee | None) -> dict[str, Any]:
    return {
        "id": rec.id,
        "employee_id": rec.employee_id,
        "employee_name": emp.full_name if emp else None,
        "employee_code": emp.employee_code if emp else None,
        "status": rec.status.value,
        "verified_qualifications": rec.verified_qualifications or [],
        "primary_source_verified": rec.primary_source_verified,
        "notes": rec.notes,
        "reviewed_by": rec.reviewed_by,
        "reviewed_at": rec.reviewed_at,
        "valid_until": rec.valid_until,
        "days_to_expiry": _days_to(rec.valid_until),
    }


def _grant_info(
    g: PrivilegeGrant, priv: ClinicalPrivilege | None, emp: Employee | None
) -> dict[str, Any]:
    return {
        "id": g.id,
        "employee_id": g.employee_id,
        "employee_name": emp.full_name if emp else None,
        "privilege_id": g.privilege_id,
        "privilege_code": priv.code if priv else None,
        "privilege_name_en": priv.name_en if priv else None,
        "category": priv.category.value if priv else None,
        "status": g.status.value,
        "scope": g.scope,
        "requested_by": g.requested_by,
        "decided_by": g.decided_by,
        "decided_at": g.decided_at,
        "granted_on": g.granted_on,
        "expires_on": g.expires_on,
        "notes": g.notes,
        "days_to_expiry": _days_to(g.expires_on),
    }


# ── catalogue ─────────────────────────────────────────────────────────
async def list_privileges(
    db: AsyncSession,
    *,
    category: str | None = None,
    department_id: uuid.UUID | None = None,
    active_only: bool = True,
) -> list[dict[str, Any]]:
    q = select(ClinicalPrivilege)
    if active_only:
        q = q.where(ClinicalPrivilege.is_active.is_(True))
    if category:
        q = q.where(
            ClinicalPrivilege.category == _coerce_enum(PrivilegeCategory, category, "category")
        )
    if department_id:
        q = q.where(ClinicalPrivilege.department_id == department_id)
    q = q.order_by(ClinicalPrivilege.code)
    rows = (await db.execute(q)).scalars().all()
    return [_privilege_row(p) for p in rows]


async def create_privilege(
    db: AsyncSession, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    category = _coerce_enum(PrivilegeCategory, payload.category, "category")
    code = payload.code.strip().upper()
    existing = (
        await db.execute(select(ClinicalPrivilege).where(ClinicalPrivilege.code == code))
    ).scalar_one_or_none()
    if existing is not None:
        raise ValueError(f"Privilege code {code!r} already in use")

    priv = ClinicalPrivilege(
        code=code,
        name_en=payload.name_en,
        name_hi=payload.name_hi,
        category=category,
        description=payload.description,
        department_id=payload.department_id,
        specialty_id=payload.specialty_id,
    )
    db.add(priv)
    await db.flush()
    _write_audit(
        db,
        user_id=actor_id,
        action="privilege.create",
        resource_type="clinical_privilege",
        resource_id=priv.id,
        metadata={"code": priv.code},
    )
    await db.commit()
    return _privilege_row(priv)


# ── credentialing dossier ─────────────────────────────────────────────
async def current_verified_record(
    db: AsyncSession, employee_id: uuid.UUID
) -> CredentialingRecord | None:
    """The employee's active, in-date ``verified`` credentialing record, if any."""
    today = date.today()
    rows = (
        await db.execute(
            select(CredentialingRecord)
            .where(
                CredentialingRecord.employee_id == employee_id,
                CredentialingRecord.status == CredentialingStatus.verified,
            )
            .order_by(CredentialingRecord.reviewed_at.desc())
        )
    ).scalars().all()
    for rec in rows:
        if rec.valid_until is None or rec.valid_until >= today:
            return rec
    return None


async def open_record(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    """Open a credentialing dossier for verification (status ``under_review``)."""
    emp = await db.get(Employee, payload.employee_id)
    if emp is None:
        raise LookupError("Employee not found")

    rec = CredentialingRecord(
        employee_id=emp.id,
        status=CredentialingStatus.under_review,
        verified_qualifications=payload.verified_qualifications or [],
        notes=payload.notes,
    )
    db.add(rec)
    await db.flush()
    _write_audit(
        db,
        user_id=actor_id,
        action="credentialing.open",
        resource_type="credentialing_record",
        resource_id=rec.id,
        metadata={"employee_id": str(emp.id)},
    )
    await db.commit()
    return _record_info(rec, emp)


async def decide_record(
    db: AsyncSession, record_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Verify or reject a credentialing dossier (the human sign-off / HITL).

    Raises:
        LookupError: record not found.
        ValueError: bad action, or the record is not awaiting a decision.
    """
    rec = await db.get(CredentialingRecord, record_id)
    if rec is None:
        raise LookupError("Credentialing record not found")
    if rec.status not in (CredentialingStatus.under_review, CredentialingStatus.draft):
        raise ValueError(f"Record is {rec.status.value}, not awaiting a decision")

    action = payload.action.strip().lower()
    if action == "verify":
        rec.status = CredentialingStatus.verified
        rec.primary_source_verified = payload.primary_source_verified
        rec.valid_until = _add_months(date.today(), payload.valid_for_months)
    elif action == "reject":
        rec.status = CredentialingStatus.rejected
    else:
        raise ValueError(f"Invalid action: {action!r} (expected 'verify' or 'reject')")

    rec.reviewed_by = actor_id
    rec.reviewed_at = datetime.now(timezone.utc)
    if payload.notes:
        rec.notes = payload.notes

    await db.flush()
    _write_audit(
        db,
        user_id=actor_id,
        action=f"credentialing.{action}",
        resource_type="credentialing_record",
        resource_id=rec.id,
        metadata={"employee_id": str(rec.employee_id)},
    )
    await db.commit()
    emp = await db.get(Employee, rec.employee_id)
    return _record_info(rec, emp)


async def list_records(
    db: AsyncSession,
    *,
    employee_id: uuid.UUID | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    q = select(CredentialingRecord)
    if employee_id:
        q = q.where(CredentialingRecord.employee_id == employee_id)
    if status:
        q = q.where(
            CredentialingRecord.status == _coerce_enum(CredentialingStatus, status, "status")
        )
    q = q.order_by(CredentialingRecord.created_at.desc())
    rows = (await db.execute(q)).scalars().all()
    out: list[dict[str, Any]] = []
    for rec in rows:
        emp = await db.get(Employee, rec.employee_id)
        out.append(_record_info(rec, emp))
    return out


# ── privilege grants (HITL lifecycle) ─────────────────────────────────
async def request_grant(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    """Open a privilege request for an employee (status ``requested``)."""
    emp = await db.get(Employee, payload.employee_id)
    if emp is None:
        raise LookupError("Employee not found")
    priv = await db.get(ClinicalPrivilege, payload.privilege_id)
    if priv is None:
        raise LookupError("Privilege not found")
    if not priv.is_active:
        raise ValueError("Privilege is inactive")

    grant = PrivilegeGrant(
        employee_id=emp.id,
        privilege_id=priv.id,
        status=GrantStatus.requested,
        scope=payload.scope,
        requested_by=actor_id,
        notes=payload.notes,
    )
    db.add(grant)
    await db.flush()
    _write_audit(
        db,
        user_id=actor_id,
        action="privilege.request",
        resource_type="privilege_grant",
        resource_id=grant.id,
        metadata={"employee_id": str(emp.id), "privilege_code": priv.code},
    )
    await db.commit()
    return _grant_info(grant, priv, emp)


async def decide_grant(
    db: AsyncSession, grant_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Grant, deny, or revoke a privilege (the HITL accept/reject gate).

    A *grant* requires the employee to hold a current ``verified``
    credentialing record — otherwise raises ``ValueError`` (→ 400).

    Raises:
        LookupError: grant not found.
        ValueError: bad action, illegal transition, or missing credentialing.
    """
    grant = await db.get(PrivilegeGrant, grant_id)
    if grant is None:
        raise LookupError("Privilege grant not found")

    action = payload.action.strip().lower()
    if action == "grant":
        if grant.status not in (GrantStatus.requested, GrantStatus.denied):
            raise ValueError(f"Grant is {grant.status.value}, cannot be granted")
        # HITL safety gate: never grant a clinical privilege to a clinician
        # without a current, verified credentialing dossier (NABH).
        if await current_verified_record(db, grant.employee_id) is None:
            raise ValueError(
                "Employee has no current verified credentialing record; "
                "complete credentialing before granting privileges"
            )
        grant.status = GrantStatus.granted
        grant.granted_on = date.today()
        grant.expires_on = _add_months(date.today(), payload.valid_for_months)
        if payload.scope is not None:
            grant.scope = payload.scope
    elif action == "deny":
        if grant.status != GrantStatus.requested:
            raise ValueError(f"Grant is {grant.status.value}, cannot be denied")
        grant.status = GrantStatus.denied
    elif action == "revoke":
        if grant.status != GrantStatus.granted:
            raise ValueError(f"Grant is {grant.status.value}, cannot be revoked")
        grant.status = GrantStatus.revoked
    else:
        raise ValueError(f"Invalid action: {action!r} (expected 'grant', 'deny' or 'revoke')")

    grant.decided_by = actor_id
    grant.decided_at = datetime.now(timezone.utc)
    if payload.notes:
        grant.notes = payload.notes

    await db.flush()
    _write_audit(
        db,
        user_id=actor_id,
        action=f"privilege.{action}",
        resource_type="privilege_grant",
        resource_id=grant.id,
        metadata={"employee_id": str(grant.employee_id)},
    )
    await db.commit()
    priv = await db.get(ClinicalPrivilege, grant.privilege_id)
    emp = await db.get(Employee, grant.employee_id)
    return _grant_info(grant, priv, emp)


async def list_grants(
    db: AsyncSession,
    *,
    employee_id: uuid.UUID | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    q = select(PrivilegeGrant)
    if employee_id:
        q = q.where(PrivilegeGrant.employee_id == employee_id)
    if status:
        q = q.where(PrivilegeGrant.status == _coerce_enum(GrantStatus, status, "status"))
    q = q.order_by(PrivilegeGrant.created_at.desc())
    rows = (await db.execute(q)).scalars().all()
    out: list[dict[str, Any]] = []
    for g in rows:
        priv = await db.get(ClinicalPrivilege, g.privilege_id)
        emp = await db.get(Employee, g.employee_id)
        out.append(_grant_info(g, priv, emp))
    return out


# ── ESS reads (signed-in clinician) ───────────────────────────────────
async def get_my_credentialing(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any] | None:
    """The signed-in clinician's latest credentialing record (or None)."""
    emp = await _resolve_employee_by_user(db, user_id)
    if emp is None:
        raise LookupError("No employee profile linked to this account")
    rec = (
        await db.execute(
            select(CredentialingRecord)
            .where(CredentialingRecord.employee_id == emp.id)
            .order_by(CredentialingRecord.created_at.desc())
        )
    ).scalars().first()
    return _record_info(rec, emp) if rec else None


async def get_my_privileges(db: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    """The signed-in clinician's privilege grants (all statuses)."""
    emp = await _resolve_employee_by_user(db, user_id)
    if emp is None:
        raise LookupError("No employee profile linked to this account")
    return await list_grants(db, employee_id=emp.id)


# ── expiry scan (re-verification housekeeping) ────────────────────────
async def scan_expiries(db: AsyncSession) -> dict[str, int]:
    """Flag past-due credentialing records and grants as ``expired``.

    Idempotent: only flips in-date → expired. Intended for a daily job
    (mirrors the planned ``license_expiry_scanner``). Returns counts.
    """
    today = date.today()
    rec_expired = 0
    recs = (
        await db.execute(
            select(CredentialingRecord).where(
                CredentialingRecord.status == CredentialingStatus.verified,
                CredentialingRecord.valid_until.is_not(None),
                CredentialingRecord.valid_until < today,
            )
        )
    ).scalars().all()
    for rec in recs:
        rec.status = CredentialingStatus.expired
        rec_expired += 1

    grant_expired = 0
    grants = (
        await db.execute(
            select(PrivilegeGrant).where(
                PrivilegeGrant.status == GrantStatus.granted,
                PrivilegeGrant.expires_on.is_not(None),
                PrivilegeGrant.expires_on < today,
            )
        )
    ).scalars().all()
    for g in grants:
        g.status = GrantStatus.expired
        grant_expired += 1

    if rec_expired or grant_expired:
        await db.commit()
    return {"records_expired": rec_expired, "grants_expired": grant_expired}
