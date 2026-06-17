"""NABH HRM evidence-pack logic (HR programme A3 — the moat capstone).

Assembles an **audit-ready compliance dossier** that maps the NABH *Human
Resource Management* (HRM) objective elements to the records Regency already
captures across the Employee/HR ERP — personnel file, professional licences,
credentialing & privileging, CME/CPD, and staff health/immunisation. This is
what a hospital presents to an NABH assessor; no generic Indian HRMS bundles
it.

Design
------
* **Read-only aggregation.** Nothing here mutates — it derives compliance from
  existing tables, so there is no new model, no migration, and no
  ``audit_logs`` write (rule #4 audits *mutations*).
* **Presentation-free.** Each element returns a stable ``code``, a ``status``
  and a ``metrics`` bag of numbers/booleans. All user-facing labels live in
  the frontend ``t.nabh.*`` i18n namespace (en/hi parity), so this layer never
  hard-codes display strings.
* **Pure evaluators.** :func:`evaluate_elements` takes already-loaded rows and
  returns the element list, so the single-employee and facility-rollup paths
  share one implementation and the rules are unit-testable in isolation.

The CME credit target is the **illustrative** default from
:mod:`app.services.cme_service` — like the statutory rates it must be verified
against the relevant council's CME policy before operational use.

Vendor-agnostic: raises ``LookupError`` for the router to map to HTTP — no
FastAPI imports here (services ``CLAUDE.md`` invariant #1).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.credentialing import (
    CredentialingRecord,
    CredentialingStatus,
    GrantStatus,
    PrivilegeGrant,
)
from app.models.duty import CmeRecord
from app.models.employee import (
    Department,
    Designation,
    Employee,
    EmployeeLicense,
    EmploymentType,
    LicenseStatus,
)
from app.models.hospital import Hospital
from app.models.performance import Appraisal, AppraisalStatus
from app.models.training import TrainingRecord, TrainingRecordStatus
from app.services.cme_service import DEFAULT_REQUIRED_CREDITS, DEFAULT_WINDOW_DAYS

# ── Compliance statuses (frontend maps to colour + label) ─────────────
COMPLIANT = "compliant"
ATTENTION = "attention"        # partial / expiring / in-progress
GAP = "gap"                    # missing / expired — blocks accreditation
NOT_APPLICABLE = "not_applicable"

# Licences within this window are flagged "attention" (mirrors the licence
# scanner's alert window) even if the stored status has not been re-classified.
LICENSE_ATTENTION_DAYS = 30

# Staff health check older than this is no longer "current" (HRM.9).
HEALTH_CHECK_VALID_DAYS = 365

# A completed appraisal older than this no longer counts as current (HRM appraisal).
APPRAISAL_VALID_DAYS = 400

# Element catalogue: (code, applies-to). ``clinical`` elements resolve to
# ``not_applicable`` for non-clinical staff. Order is the assessor's reading
# order and is preserved in every response.
ELEMENT_CODES: list[tuple[str, str]] = [
    ("HRM.1", "all"),       # personnel file completeness
    ("HRM.9", "all"),       # staff health & immunisation
    ("HRM.CRED", "clinical"),  # credentialing — primary-source verified & current
    ("HRM.PRIV", "clinical"),  # privileging — scoped privileges granted
    ("HRM.LIC", "clinical"),   # licence / registration currency
    ("HRM.5", "clinical"),     # CME / CPD currency
    ("HRM.APPRAISAL", "all"),  # performance appraisal evidence (Phase 2 PMS)
    ("HRM.TRAINING", "all"),   # induction / in-service training evidence (Phase 2 L&D)
]


def _days_to(d: date | None) -> int | None:
    return None if d is None else (d - date.today()).days


def _element(code: str, status: str, applicable: bool, metrics: dict[str, Any]) -> dict[str, Any]:
    return {"code": code, "status": status, "applicable": applicable, "metrics": metrics}


# ── per-element evaluators (pure — operate on loaded rows) ─────────────
def _eval_personnel_file(emp: Employee) -> dict[str, Any]:
    """HRM.1 — every staff member has a complete personnel file."""
    required = {
        "date_of_birth": emp.date_of_birth is not None,
        "gender": emp.gender is not None,
        "contact": bool(emp.personal_phone or emp.personal_email),
        "department": emp.department_id is not None,
        "designation": emp.designation_id is not None,
        "date_of_joining": emp.date_of_joining is not None,
        "qualifications": bool(emp.qualifications),
        "statutory_id": bool(emp.uan or emp.pan or emp.esic_number),
    }
    missing = sorted(k for k, present in required.items() if not present)
    total = len(required)
    if not missing:
        status = COMPLIANT
    elif len(missing) <= 2:
        status = ATTENTION
    else:
        status = GAP
    return _element(
        "HRM.1", status, True,
        {"present": total - len(missing), "total": total, "missing": missing},
    )


def _eval_staff_health(emp: Employee) -> dict[str, Any]:
    """HRM.9 — staff health profile: immunisation + periodic health check."""
    immunizations = list(emp.immunizations or [])
    hc = emp.last_health_check
    hc_age = (date.today() - hc).days if hc else None
    has_imm = len(immunizations) > 0
    has_recent_hc = hc is not None and hc_age is not None and hc_age <= HEALTH_CHECK_VALID_DAYS
    if has_imm and has_recent_hc:
        status = COMPLIANT
    elif has_imm or hc is not None:
        status = ATTENTION
    else:
        status = GAP
    return _element(
        "HRM.9", status, True,
        {
            "immunization_count": len(immunizations),
            "immunizations": immunizations,
            "last_health_check": hc,
            "health_check_age_days": hc_age,
        },
    )


def _eval_credentialing(records: list[CredentialingRecord], is_clinical: bool) -> dict[str, Any]:
    """HRM credentialing — a current, primary-source-verified dossier."""
    if not is_clinical:
        return _element("HRM.CRED", NOT_APPLICABLE, False, {})
    today = date.today()
    current_verified = next(
        (
            r for r in records
            if r.status == CredentialingStatus.verified
            and (r.valid_until is None or r.valid_until >= today)
        ),
        None,
    )
    in_progress = any(
        r.status in (CredentialingStatus.under_review, CredentialingStatus.draft) for r in records
    )
    if current_verified is not None:
        status = COMPLIANT
    elif in_progress:
        status = ATTENTION
    else:
        status = GAP
    # ``latest_status`` is a display metric only — avoid sorting by the
    # server-generated ``created_at`` (unpopulated until commit/refresh).
    latest_status = current_verified.status.value if current_verified else (
        records[-1].status.value if records else None
    )
    return _element(
        "HRM.CRED", status, True,
        {
            "has_current_verified": current_verified is not None,
            "latest_status": latest_status,
            "days_to_expiry": _days_to(current_verified.valid_until) if current_verified else None,
            "record_count": len(records),
        },
    )


def _eval_privileging(grants: list[PrivilegeGrant], is_clinical: bool) -> dict[str, Any]:
    """HRM privileging — scoped clinical privileges granted and in-date."""
    if not is_clinical:
        return _element("HRM.PRIV", NOT_APPLICABLE, False, {})
    today = date.today()
    granted_active = [
        g for g in grants
        if g.status == GrantStatus.granted and (g.expires_on is None or g.expires_on >= today)
    ]
    requested = [g for g in grants if g.status == GrantStatus.requested]
    if granted_active:
        status = COMPLIANT
    elif requested or grants:
        status = ATTENTION  # request pending, or only expired/denied grants on file
    else:
        status = GAP
    return _element(
        "HRM.PRIV", status, True,
        {"granted_count": len(granted_active), "requested_count": len(requested),
         "total": len(grants)},
    )


def _eval_license(licenses: list[EmployeeLicense], is_clinical: bool) -> dict[str, Any]:
    """HRM licence currency — professional registrations are current.

    Compliance is derived from the expiry *date* (not just the stored status)
    so a pack is correct even before the daily licence scanner re-classifies a
    row — an expiry in the past is ``expired`` regardless of stored status.
    """
    if not is_clinical and not licenses:
        return _element("HRM.LIC", NOT_APPLICABLE, False, {})
    today = date.today()
    expired = expiring = active = 0
    next_expiry: date | None = None
    for lic in licenses:
        exp = lic.expires_on
        if exp is None:
            active += 1
            continue
        if next_expiry is None or exp < next_expiry:
            next_expiry = exp
        days = (exp - today).days
        if days < 0 or lic.status == LicenseStatus.expired:
            expired += 1
        elif days <= LICENSE_ATTENTION_DAYS or lic.status == LicenseStatus.expiring_soon:
            expiring += 1
        else:
            active += 1
    if not licenses:
        status = GAP  # clinical staff must hold a registration
    elif expired:
        status = GAP
    elif expiring:
        status = ATTENTION
    else:
        status = COMPLIANT
    return _element(
        "HRM.LIC", status, True,
        {"total": len(licenses), "active": active, "expiring": expiring,
         "expired": expired, "next_expiry": next_expiry},
    )


def _eval_cme(cme_records: list[CmeRecord], is_clinical: bool) -> dict[str, Any]:
    """HRM.5 — CME/CPD credits meet the (illustrative) renewal target."""
    if not is_clinical:
        return _element("HRM.5", NOT_APPLICABLE, False, {})
    today = date.today()
    window_from = today.toordinal() - DEFAULT_WINDOW_DAYS
    total = round(
        sum(r.credits for r in cme_records if r.activity_date.toordinal() >= window_from), 2
    )
    required = DEFAULT_REQUIRED_CREDITS
    eligible = total >= required
    if eligible:
        status = COMPLIANT
    elif total > 0:
        status = ATTENTION
    else:
        status = GAP
    return _element(
        "HRM.5", status, True,
        {"total_credits": total, "required_credits": required,
         "shortfall": round(max(0.0, required - total), 2), "eligible": eligible},
    )


def _eval_appraisal(appraisals: list[Appraisal]) -> dict[str, Any]:
    """HRM appraisal evidence — a recent completed performance appraisal."""
    today = date.today()
    completed = [a for a in appraisals if a.status == AppraisalStatus.completed]
    in_progress = any(
        a.status in (AppraisalStatus.self_review, AppraisalStatus.manager_review)
        for a in appraisals
    )

    def _recent(a: Appraisal) -> bool:
        when = a.finalized_at.date() if a.finalized_at else None
        return when is not None and (today - when).days <= APPRAISAL_VALID_DAYS

    current = next((a for a in completed if _recent(a)), None)
    if current is not None:
        status = COMPLIANT
    elif completed or in_progress:
        status = ATTENTION  # has an appraisal, but stale or still running
    else:
        status = GAP
    return _element(
        "HRM.APPRAISAL", status, True,
        {
            "has_recent_completed": current is not None,
            "completed_count": len(completed),
            "in_progress": in_progress,
            "latest_overall": current.overall_rating if current else None,
        },
    )


def _eval_training(trainings: list[TrainingRecord]) -> dict[str, Any]:
    """HRM training evidence — current mandatory induction / in-service training."""
    today = date.today()
    completed = [t for t in trainings if t.status == TrainingRecordStatus.completed]
    nominated = any(t.status == TrainingRecordStatus.nominated for t in trainings)

    def _current(t: TrainingRecord) -> bool:
        return t.expires_on is None or t.expires_on >= today

    mandatory_current = any(t.is_mandatory and _current(t) for t in completed)
    expired_mandatory = any(t.is_mandatory and not _current(t) for t in completed)
    if mandatory_current:
        status = COMPLIANT
    elif completed or nominated:
        status = ATTENTION  # has training, but not current mandatory (or only optional)
    else:
        status = GAP
    return _element(
        "HRM.TRAINING", status, True,
        {
            "mandatory_current": mandatory_current,
            "completed_count": len(completed),
            "expired_mandatory": expired_mandatory,
            "nominated": nominated,
        },
    )


def _is_clinical(
    emp: Employee,
    *,
    licenses: list[EmployeeLicense],
    cred_records: list[CredentialingRecord],
    cme_records: list[CmeRecord],
) -> bool:
    """A staff member is in scope for clinical-governance elements if they are
    a doctor, hold a professional licence, or already have credentialing/CME
    activity — or are engaged as a consultant/locum clinician."""
    return (
        emp.doctor_id is not None
        or bool(licenses)
        or bool(cred_records)
        or bool(cme_records)
        or emp.employment_type in (EmploymentType.consultant, EmploymentType.locum)
    )


def evaluate_elements(
    *,
    emp: Employee,
    licenses: list[EmployeeLicense],
    cred_records: list[CredentialingRecord],
    grants: list[PrivilegeGrant],
    cme_records: list[CmeRecord],
    appraisals: list[Appraisal] | None = None,
    trainings: list[TrainingRecord] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Evaluate every NABH HRM element for one employee from loaded rows."""
    clinical = _is_clinical(
        emp, licenses=licenses, cred_records=cred_records, cme_records=cme_records
    )
    elements = [
        _eval_personnel_file(emp),
        _eval_staff_health(emp),
        _eval_credentialing(cred_records, clinical),
        _eval_privileging(grants, clinical),
        _eval_license(licenses, clinical),
        _eval_cme(cme_records, clinical),
        _eval_appraisal(appraisals or []),
        _eval_training(trainings or []),
    ]
    return elements, clinical


def _rollup(elements: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarise an element list into counts, a readiness band and a score."""
    applicable = [e for e in elements if e["status"] != NOT_APPLICABLE]
    compliant = sum(1 for e in applicable if e["status"] == COMPLIANT)
    attention = sum(1 for e in applicable if e["status"] == ATTENTION)
    gap = sum(1 for e in applicable if e["status"] == GAP)
    score = round(compliant / len(applicable) * 100) if applicable else 100
    if gap:
        readiness = "action_required"
    elif attention:
        readiness = "minor_gaps"
    else:
        readiness = "ready"
    return {
        "score": score,
        "applicable_count": len(applicable),
        "compliant_count": compliant,
        "attention_count": attention,
        "gap_count": gap,
        "readiness": readiness,
    }


# ── data loading ──────────────────────────────────────────────────────
def _group_by_employee(rows: list[Any]) -> dict[uuid.UUID, list[Any]]:
    bucket: dict[uuid.UUID, list[Any]] = {}
    for row in rows:
        bucket.setdefault(row.employee_id, []).append(row)
    return bucket


async def _load_for_employees(
    db: AsyncSession, employee_ids: list[uuid.UUID]
) -> dict[str, dict[uuid.UUID, list[Any]]]:
    """Bulk-load the evidence rows for a set of employees, grouped by id.

    One query per table (not per employee) keeps the facility rollup off the
    N+1 path.
    """
    grouped: dict[str, dict[uuid.UUID, list[Any]]] = {
        "licenses": {}, "creds": {}, "grants": {}, "cme": {}, "appraisals": {}, "trainings": {}
    }
    if not employee_ids:
        return grouped
    licenses = (await db.execute(
        select(EmployeeLicense).where(EmployeeLicense.employee_id.in_(employee_ids))
    )).scalars().all()
    creds = (await db.execute(
        select(CredentialingRecord).where(CredentialingRecord.employee_id.in_(employee_ids))
    )).scalars().all()
    grants = (await db.execute(
        select(PrivilegeGrant).where(PrivilegeGrant.employee_id.in_(employee_ids))
    )).scalars().all()
    cme = (await db.execute(
        select(CmeRecord).where(CmeRecord.employee_id.in_(employee_ids))
    )).scalars().all()
    appraisals = (await db.execute(
        select(Appraisal).where(Appraisal.employee_id.in_(employee_ids))
    )).scalars().all()
    trainings = (await db.execute(
        select(TrainingRecord).where(TrainingRecord.employee_id.in_(employee_ids))
    )).scalars().all()
    grouped["licenses"] = _group_by_employee(list(licenses))
    grouped["creds"] = _group_by_employee(list(creds))
    grouped["grants"] = _group_by_employee(list(grants))
    grouped["cme"] = _group_by_employee(list(cme))
    grouped["appraisals"] = _group_by_employee(list(appraisals))
    grouped["trainings"] = _group_by_employee(list(trainings))
    return grouped


async def _employee_meta(db: AsyncSession, emp: Employee) -> dict[str, Any]:
    dept = await db.get(Department, emp.department_id) if emp.department_id else None
    desig = await db.get(Designation, emp.designation_id) if emp.designation_id else None
    hosp = await db.get(Hospital, emp.hospital_id) if emp.hospital_id else None
    return {
        "department": dept.name_en if dept else None,
        "designation": desig.name_en if desig else None,
        "hospital": hosp.name_en if hosp else None,
    }


# ── public API ────────────────────────────────────────────────────────
async def build_evidence(db: AsyncSession, employee_id: uuid.UUID) -> dict[str, Any]:
    """Assemble the full NABH HRM evidence pack for one employee.

    Raises:
        LookupError: employee not found.
    """
    emp = await db.get(Employee, employee_id)
    if emp is None:
        raise LookupError("Employee not found")

    grouped = await _load_for_employees(db, [employee_id])
    elements, clinical = evaluate_elements(
        emp=emp,
        licenses=grouped["licenses"].get(employee_id, []),
        cred_records=grouped["creds"].get(employee_id, []),
        grants=grouped["grants"].get(employee_id, []),
        cme_records=grouped["cme"].get(employee_id, []),
        appraisals=grouped["appraisals"].get(employee_id, []),
        trainings=grouped["trainings"].get(employee_id, []),
    )
    meta = await _employee_meta(db, emp)
    return {
        "employee_id": emp.id,
        "employee_code": emp.employee_code,
        "employee_name": emp.full_name,
        "is_clinical": clinical,
        "generated_at": datetime.now(timezone.utc),
        "elements": elements,
        **meta,
        **_rollup(elements),
    }


async def facility_summary(
    db: AsyncSession,
    *,
    hospital_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Roll NABH HRM compliance up across the (optionally filtered) workforce.

    Returns per-element aggregate counts, an overall readiness percentage and
    the list of staff carrying at least one gap — the assessor-facing view.
    """
    q = select(Employee).where(Employee.is_active.is_(True))
    if hospital_id:
        q = q.where(Employee.hospital_id == hospital_id)
    if department_id:
        q = q.where(Employee.department_id == department_id)
    q = q.order_by(Employee.employee_code)
    employees = (await db.execute(q)).scalars().all()

    grouped = await _load_for_employees(db, [e.id for e in employees])

    # Per-element aggregate buckets, seeded so every element always appears.
    stats: dict[str, dict[str, int]] = {
        code: {"compliant": 0, "attention": 0, "gap": 0, "applicable": 0, "not_applicable": 0}
        for code, _ in ELEMENT_CODES
    }
    staff_gaps: list[dict[str, Any]] = []
    clinical_staff = 0
    total_compliant = total_applicable = 0

    for emp in employees:
        elements, clinical = evaluate_elements(
            emp=emp,
            licenses=grouped["licenses"].get(emp.id, []),
            cred_records=grouped["creds"].get(emp.id, []),
            grants=grouped["grants"].get(emp.id, []),
            cme_records=grouped["cme"].get(emp.id, []),
            appraisals=grouped["appraisals"].get(emp.id, []),
            trainings=grouped["trainings"].get(emp.id, []),
        )
        if clinical:
            clinical_staff += 1
        gap_codes: list[str] = []
        for el in elements:
            bucket = stats[el["code"]]
            status = el["status"]
            if status == NOT_APPLICABLE:
                bucket["not_applicable"] += 1
                continue
            bucket["applicable"] += 1
            bucket[status] += 1
            total_applicable += 1
            if status == COMPLIANT:
                total_compliant += 1
            elif status == GAP:
                gap_codes.append(el["code"])
        if gap_codes:
            staff_gaps.append({
                "employee_id": emp.id,
                "employee_code": emp.employee_code,
                "employee_name": emp.full_name,
                "gap_codes": gap_codes,
                "gap_count": len(gap_codes),
            })

    staff_gaps.sort(key=lambda s: s["gap_count"], reverse=True)
    elements_summary = [
        {"code": code, "applies_to": applies, **stats[code]} for code, applies in ELEMENT_CODES
    ]
    readiness_score = round(total_compliant / total_applicable * 100) if total_applicable else 100
    return {
        "generated_at": datetime.now(timezone.utc),
        "hospital_id": hospital_id,
        "department_id": department_id,
        "total_staff": len(employees),
        "clinical_staff": clinical_staff,
        "readiness_score": readiness_score,
        "staff_with_gaps": len(staff_gaps),
        "elements": elements_summary,
        "gaps": staff_gaps[:50],
    }
