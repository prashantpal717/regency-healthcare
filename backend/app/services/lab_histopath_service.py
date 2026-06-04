"""Histopathology / cytology service (L3-E).

The narrative anatomic-pathology workflow: register a case, capture the
gross + microscopic descriptions and diagnosis as it progresses, and sign
it out (report) — which notifies the patient. Distinct from the numeric
analyte path; no reference ranges or flags.

Conventions: vendor-agnostic; raises ``ValueError``/``LookupError``; owns
its transaction; audit + patient notification on report.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.doctor import Doctor
from app.models.lab_histopath import HistopathCase, HistopathStatus
from app.models.patient import Patient
from app.services import notification_service

log = structlog.get_logger()


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _accession(db: AsyncSession) -> str:
    prefix = f"HP-{date.today():%Y%m%d}-"
    used = (
        await db.execute(
            select(func.count())
            .select_from(HistopathCase)
            .where(HistopathCase.accession_number.like(f"{prefix}%"))
        )
    ).scalar_one()
    return f"{prefix}{used + 1:04d}"


def _serialise(case: HistopathCase, *, patient_name: str | None, pathologist: str | None) -> dict[str, Any]:
    return {
        "id": case.id,
        "patient_id": case.patient_id,
        "patient_name": patient_name,
        "accession_number": case.accession_number,
        "specimen_type": case.specimen_type,
        "clinical_history": case.clinical_history,
        "gross_description": case.gross_description,
        "microscopic_description": case.microscopic_description,
        "diagnosis": case.diagnosis,
        "status": case.status.value,
        "pathologist_name": pathologist,
        "reported_at": case.reported_at,
        "created_at": case.created_at,
    }


async def list_cases(
    db: AsyncSession, *, hospital_id: UUID | None = None, case_status: str | None = None
) -> list[dict[str, Any]]:
    stmt = select(HistopathCase, Patient.full_name).outerjoin(
        Patient, HistopathCase.patient_id == Patient.id
    )
    if hospital_id:
        stmt = stmt.where(HistopathCase.hospital_id == hospital_id)
    if case_status:
        stmt = stmt.where(HistopathCase.status == case_status)
    stmt = stmt.order_by(HistopathCase.created_at.desc())
    rows = (await db.execute(stmt)).all()
    return [_serialise(c, patient_name=name, pathologist=None) for c, name in rows]


async def get_case(db: AsyncSession, case_id: UUID) -> dict[str, Any] | None:
    case = (
        await db.execute(select(HistopathCase).where(HistopathCase.id == case_id))
    ).scalar_one_or_none()
    if case is None:
        return None
    patient = (
        await db.execute(select(Patient).where(Patient.id == case.patient_id))
    ).scalar_one_or_none()
    pathologist = None
    if case.pathologist_id:
        pathologist = (
            await db.execute(select(Doctor).where(Doctor.id == case.pathologist_id))
        ).scalar_one_or_none()
    return _serialise(
        case,
        patient_name=patient.full_name if patient else None,
        pathologist=pathologist.full_name if pathologist else None,
    )


async def create_case(
    db: AsyncSession,
    *,
    patient_id: UUID,
    specimen_type: str,
    clinical_history: str | None = None,
    order_id: UUID | None = None,
    hospital_id: UUID | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Register a new anatomic-pathology case.

    Raises:
        LookupError: patient not found.
        ValueError: missing specimen type.
    """
    if not (specimen_type or "").strip():
        raise ValueError("Specimen type is required.")
    patient = (
        await db.execute(select(Patient).where(Patient.id == patient_id))
    ).scalar_one_or_none()
    if patient is None:
        raise LookupError("Patient not found")

    case = HistopathCase(
        id=uuid.uuid4(),
        hospital_id=hospital_id,
        patient_id=patient_id,
        order_id=order_id,
        accession_number=await _accession(db),
        specimen_type=specimen_type.strip(),
        clinical_history=clinical_history,
        status=HistopathStatus.received,
        created_by=user_id,
    )
    db.add(case)
    await db.commit()
    log.info("histopath_case_created", case_id=str(case.id))
    return await get_case(db, case.id)  # type: ignore[return-value]


async def update_case(
    db: AsyncSession,
    *,
    case_id: UUID,
    gross_description: str | None = None,
    microscopic_description: str | None = None,
    diagnosis: str | None = None,
    status: str | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Save narrative fields and/or advance the case status (not report).

    Raises:
        LookupError: case not found.
        ValueError: bad status, or attempting to report here (use report_case).
    """
    case = (
        await db.execute(select(HistopathCase).where(HistopathCase.id == case_id))
    ).scalar_one_or_none()
    if case is None:
        raise LookupError("Histopathology case not found")
    if case.status == HistopathStatus.reported:
        raise ValueError("A reported case can no longer be edited.")

    if gross_description is not None:
        case.gross_description = gross_description
    if microscopic_description is not None:
        case.microscopic_description = microscopic_description
    if diagnosis is not None:
        case.diagnosis = diagnosis
    if status is not None:
        try:
            new_status = HistopathStatus(status)
        except ValueError as exc:
            raise ValueError("Invalid status. Use received | grossing | microscopy.") from exc
        if new_status == HistopathStatus.reported:
            raise ValueError("Use the report action to sign out a case.")
        case.status = new_status

    db.add(AuditLog(
        id=uuid.uuid4(), user_id=user_id, action="lab.histopath.update",
        resource_type="histopath_case", resource_id=case.id, metadata_={},
    ))
    await db.commit()
    return await get_case(db, case_id)  # type: ignore[return-value]


async def report_case(
    db: AsyncSession,
    *,
    case_id: UUID,
    pathologist_id: UUID | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Sign out a case: requires a diagnosis; notifies the patient.

    Raises:
        LookupError: case not found.
        ValueError: no diagnosis, or already reported.
    """
    case = (
        await db.execute(select(HistopathCase).where(HistopathCase.id == case_id))
    ).scalar_one_or_none()
    if case is None:
        raise LookupError("Histopathology case not found")
    if case.status == HistopathStatus.reported:
        raise ValueError("This case is already reported.")
    if not (case.diagnosis or "").strip():
        raise ValueError("A diagnosis is required to sign out the case.")

    case.status = HistopathStatus.reported
    case.pathologist_id = pathologist_id
    case.reported_at = _now()
    db.add(AuditLog(
        id=uuid.uuid4(), user_id=user_id, action="lab.histopath.report",
        resource_type="histopath_case", resource_id=case.id,
        metadata_={"pathologist_id": str(pathologist_id) if pathologist_id else None},
    ))
    await db.commit()
    log.info("histopath_case_reported", case_id=str(case.id))

    patient = (
        await db.execute(select(Patient).where(Patient.id == case.patient_id))
    ).scalar_one_or_none()
    if patient is not None and patient.user_id is not None:
        await notification_service.create_notification(
            user_id=patient.user_id,
            event_type="lab_report_released",
            title_en="Histopathology report ready",
            title_hi="हिस्टोपैथोलॉजी रिपोर्ट तैयार है",
            message_en=f"Your {case.specimen_type} histopathology report is now available.",
            message_hi=f"आपकी {case.specimen_type} हिस्टोपैथोलॉजी रिपोर्ट अब उपलब्ध है।",
            db=db,
            metadata={"histopath_case_id": str(case.id)},
        )
    return await get_case(db, case_id)  # type: ignore[return-value]
