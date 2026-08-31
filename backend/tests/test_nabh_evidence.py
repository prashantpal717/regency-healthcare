"""HR programme A3 — NABH HRM evidence-pack tests.

Covers the per-element compliance rules (personnel file, staff health,
credentialing, privileging, licence currency, CME), the clinical-vs-non-clinical
applicability gate, the facility rollup + staff-gaps list, and the HR role gate
on the endpoints.

The evidence service is read-only, so most assertions call it directly with the
test session; the role gate is exercised over HTTP.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services import nabh_evidence_service as svc


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def org(db: AsyncSession):
    """A hospital + department + designation → (hospital_id, dept_id, desig_id)."""
    from app.models.employee import Department, Designation
    from app.models.hospital import Hospital

    h = Hospital(
        name_en="NABH Hospital", name_hi="x", slug=f"nh-{uuid.uuid4().hex[:8]}",
        city="Kanpur", phone="0512-0", emergency_phone="8127248127",
        total_beds=40, icu_beds=6, nabh_accredited=True, established_year=2008,
    )
    db.add(h)
    await db.flush()
    dept = Department(hospital_id=h.id, name_en="ICU")
    desig = Designation(name_en="Consultant", grade="C1")
    db.add_all([dept, desig])
    await db.flush()
    return h.id, dept.id, desig.id


async def _employee(db: AsyncSession, org, *, clinical: bool = True, full_file: bool = True):
    """Create an employee; ``full_file`` populates every HRM.1 field."""
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.patient import Gender

    hospital_id, dept_id, desig_id = org
    kwargs: dict = {
        "employee_code": f"N-{uuid.uuid4().hex[:6]}",
        "full_name": "Dr Asha Rao",
        "hospital_id": hospital_id,
        "employment_type": EmploymentType.consultant if clinical else EmploymentType.full_time,
        "status": EmployeeStatus.active,
    }
    if full_file:
        kwargs.update(
            date_of_birth=date(1985, 3, 1),
            gender=Gender.female,
            personal_phone="9000000000",
            department_id=dept_id,
            designation_id=desig_id,
            date_of_joining=date.today() - timedelta(days=900),
            qualifications=["MBBS", "MD"],
            uan="100200300400",
            immunizations=["Hepatitis B", "COVID-19"],
            last_health_check=date.today() - timedelta(days=90),
        )
    emp = Employee(**kwargs)
    db.add(emp)
    await db.flush()
    return emp


async def _add_license(db: AsyncSession, emp_id, *, days_to_expiry: int):
    from app.models.employee import EmployeeLicense, LicenseStatus, LicenseType

    lic = EmployeeLicense(
        employee_id=emp_id, license_type=LicenseType.nmc, status=LicenseStatus.active,
        license_number="NMC-1", expires_on=date.today() + timedelta(days=days_to_expiry),
    )
    db.add(lic)
    await db.flush()
    return lic


async def _add_verified_credentialing(db: AsyncSession, emp_id):
    from datetime import datetime, timezone

    from app.models.credentialing import CredentialingRecord, CredentialingStatus

    rec = CredentialingRecord(
        employee_id=emp_id, status=CredentialingStatus.verified, primary_source_verified=True,
        reviewed_at=datetime.now(timezone.utc), valid_until=date.today() + timedelta(days=300),
    )
    db.add(rec)
    await db.flush()
    return rec


async def _add_granted_privilege(db: AsyncSession, emp_id):
    from app.models.credentialing import (
        ClinicalPrivilege,
        GrantStatus,
        PrivilegeCategory,
        PrivilegeGrant,
    )

    priv = ClinicalPrivilege(
        code=f"P-{uuid.uuid4().hex[:6]}", name_en="Admit ICU", category=PrivilegeCategory.admission,
    )
    db.add(priv)
    await db.flush()
    grant = PrivilegeGrant(
        employee_id=emp_id, privilege_id=priv.id, status=GrantStatus.granted,
        granted_on=date.today(), expires_on=date.today() + timedelta(days=300),
    )
    db.add(grant)
    await db.flush()
    return grant


async def _add_cme(db: AsyncSession, emp_id, *, credit_value: float):
    from app.models.duty import CmeCategory, CmeRecord

    rec = CmeRecord(
        employee_id=emp_id, title="Conf", category=CmeCategory.conference,
        credits=credit_value, activity_date=date.today() - timedelta(days=30),
    )
    db.add(rec)
    await db.flush()
    return rec


async def _add_completed_appraisal(db: AsyncSession, emp_id):
    from datetime import datetime, timezone

    from app.models.performance import Appraisal, AppraisalCycle, AppraisalCycleStatus, AppraisalStatus

    cycle = AppraisalCycle(name="Cycle", status=AppraisalCycleStatus.active)
    db.add(cycle)
    await db.flush()
    appraisal = Appraisal(
        cycle_id=cycle.id, employee_id=emp_id, employee_name="x",
        status=AppraisalStatus.completed, overall_rating=4.0,
        finalized_at=datetime.now(timezone.utc) - timedelta(days=20),
    )
    db.add(appraisal)
    await db.flush()
    return appraisal


async def _add_completed_training(db: AsyncSession, emp_id):
    from app.models.training import TrainingCourse, TrainingRecord, TrainingRecordStatus

    course = TrainingCourse(title="Fire & BLS", is_mandatory=True, validity_days=365)
    db.add(course)
    await db.flush()
    rec = TrainingRecord(
        employee_id=emp_id, employee_name="x", course_id=course.id, course_title=course.title,
        is_mandatory=True, status=TrainingRecordStatus.completed,
        completed_on=date.today() - timedelta(days=10), expires_on=date.today() + timedelta(days=355),
    )
    db.add(rec)
    await db.flush()
    return rec


def _by_code(pack: dict) -> dict[str, dict]:
    return {e["code"]: e for e in pack["elements"]}


async def test_clinical_employee_fully_compliant(db: AsyncSession, org) -> None:
    emp = await _employee(db, org)
    await _add_license(db, emp.id, days_to_expiry=200)
    await _add_verified_credentialing(db, emp.id)
    await _add_granted_privilege(db, emp.id)
    await _add_cme(db, emp.id, credit_value=svc.DEFAULT_REQUIRED_CREDITS + 5)
    await _add_completed_appraisal(db, emp.id)
    await _add_completed_training(db, emp.id)

    pack = await svc.build_evidence(db, emp.id)
    elements = _by_code(pack)
    assert pack["is_clinical"] is True
    assert all(e["status"] == svc.COMPLIANT for e in pack["elements"]), elements
    assert pack["score"] == 100
    assert pack["gap_count"] == 0
    assert pack["readiness"] == "ready"


async def test_uncredentialed_clinician_has_gaps(db: AsyncSession, org) -> None:
    # Clinical (has a licence) but no credentialing / privilege / CME on file.
    emp = await _employee(db, org)
    await _add_license(db, emp.id, days_to_expiry=200)

    pack = await svc.build_evidence(db, emp.id)
    elements = _by_code(pack)
    assert elements["HRM.CRED"]["status"] == svc.GAP
    assert elements["HRM.PRIV"]["status"] == svc.GAP
    assert elements["HRM.5"]["status"] == svc.GAP
    assert elements["HRM.LIC"]["status"] == svc.COMPLIANT
    assert pack["readiness"] == "action_required"
    assert pack["gap_count"] >= 3


async def test_expired_license_is_gap_and_expiring_is_attention(db: AsyncSession, org) -> None:
    emp = await _employee(db, org)
    await _add_license(db, emp.id, days_to_expiry=-3)  # already past expiry
    pack = await svc.build_evidence(db, emp.id)
    assert _by_code(pack)["HRM.LIC"]["status"] == svc.GAP

    emp2 = await _employee(db, org)
    await _add_license(db, emp2.id, days_to_expiry=15)  # within the 30d window
    pack2 = await svc.build_evidence(db, emp2.id)
    assert _by_code(pack2)["HRM.LIC"]["status"] == svc.ATTENTION


async def test_non_clinical_employee_marks_clinical_elements_na(db: AsyncSession, org) -> None:
    from app.models.employee import EmploymentType

    emp = await _employee(db, org)
    emp.employment_type = EmploymentType.full_time  # non-clinical, no licence/cred/cme
    await db.flush()

    pack = await svc.build_evidence(db, emp.id)
    elements = _by_code(pack)
    assert pack["is_clinical"] is False
    for code in ("HRM.CRED", "HRM.PRIV", "HRM.LIC", "HRM.5"):
        assert elements[code]["status"] == svc.NOT_APPLICABLE
        assert elements[code]["applicable"] is False
    # Personnel file + staff health still apply (and are complete here).
    assert elements["HRM.1"]["status"] == svc.COMPLIANT
    assert elements["HRM.9"]["status"] == svc.COMPLIANT
    # Appraisal + training apply to all staff; none on file → gap
    # (HRM.1, HRM.9, HRM.APPRAISAL, HRM.TRAINING applicable).
    assert elements["HRM.APPRAISAL"]["status"] == svc.GAP
    assert elements["HRM.TRAINING"]["status"] == svc.GAP
    assert pack["applicable_count"] == 4


async def test_incomplete_personnel_file_and_missing_health(db: AsyncSession, org) -> None:
    emp = await _employee(db, org, full_file=False)
    pack = await svc.build_evidence(db, emp.id)
    elements = _by_code(pack)
    # Many fields missing → gap; no immunisation/health record → gap.
    assert elements["HRM.1"]["status"] == svc.GAP
    assert elements["HRM.1"]["metrics"]["missing"]
    assert elements["HRM.9"]["status"] == svc.GAP


async def test_facility_summary_aggregates_and_lists_gaps(db: AsyncSession, org) -> None:
    # One fully-compliant clinician + one un-credentialed clinician with gaps.
    good = await _employee(db, org)
    await _add_license(db, good.id, days_to_expiry=200)
    await _add_verified_credentialing(db, good.id)
    await _add_granted_privilege(db, good.id)
    await _add_cme(db, good.id, credit_value=svc.DEFAULT_REQUIRED_CREDITS + 1)
    await _add_completed_appraisal(db, good.id)
    await _add_completed_training(db, good.id)

    bad = await _employee(db, org)
    await _add_license(db, bad.id, days_to_expiry=200)  # clinical but nothing else

    summary = await svc.facility_summary(db, hospital_id=org[0])
    assert summary["total_staff"] == 2
    assert summary["clinical_staff"] == 2
    assert summary["staff_with_gaps"] == 1
    assert summary["gaps"][0]["employee_id"] == bad.id
    assert "HRM.CRED" in summary["gaps"][0]["gap_codes"]
    cred = next(e for e in summary["elements"] if e["code"] == "HRM.CRED")
    assert cred["compliant"] == 1
    assert cred["gap"] == 1
    assert 0 < summary["readiness_score"] < 100


async def test_endpoints_require_hr_role(client: httpx.AsyncClient, db: AsyncSession, org) -> None:
    emp = await _employee(db, org)
    # Patient role is rejected by the HR gate.
    r = await client.get("/api/hr/nabh/summary", headers=_auth("patient"))
    assert r.status_code == 403
    r2 = await client.get(f"/api/hr/nabh/evidence/{emp.id}", headers=_auth("patient"))
    assert r2.status_code == 403
    # HR manager succeeds; unknown employee → 404.
    ok = await client.get("/api/hr/nabh/summary", headers=_auth("hr_manager"))
    assert ok.status_code == 200
    missing = await client.get(f"/api/hr/nabh/evidence/{uuid.uuid4()}", headers=_auth("hr_manager"))
    assert missing.status_code == 404
