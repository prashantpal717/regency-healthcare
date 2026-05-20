"""Lab report service — structured lab results with AI summaries and trending."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.lab_report import (
    LabReport,
    LabReportStatus,
    LabReportSummary,
    LabResultItem,
)

log = structlog.get_logger()


async def get_lab_reports(
    patient_id: UUID,
    db: AsyncSession,
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> list[dict[str, Any]]:
    q = (
        select(LabReport, Doctor, Hospital)
        .outerjoin(Doctor, LabReport.ordered_by == Doctor.id)
        .outerjoin(Hospital, LabReport.hospital_id == Hospital.id)
        .where(LabReport.patient_id == patient_id)
    )
    if status:
        q = q.where(LabReport.status == status)
    q = q.order_by(LabReport.report_date.desc()).offset((page - 1) * size).limit(size)

    rows = (await db.execute(q)).all()
    return [
        {
            "id": r.LabReport.id,
            "panel_name": r.LabReport.panel_name,
            "panel_name_hi": r.LabReport.panel_name_hi,
            "status": r.LabReport.status.value,
            "report_date": r.LabReport.report_date,
            "has_critical": r.LabReport.has_critical,
            "released_at": r.LabReport.released_at,
            "ordered_by_name": r.Doctor.full_name if r.Doctor else None,
            "hospital_name": r.Hospital.name_en if r.Hospital else None,
        }
        for r in rows
    ]


async def get_lab_report_detail(
    report_id: UUID, db: AsyncSession
) -> dict[str, Any] | None:
    report = (
        await db.execute(
            select(LabReport)
            .options(
                selectinload(LabReport.result_items),
                selectinload(LabReport.summary),
            )
            .where(LabReport.id == report_id)
        )
    ).scalar_one_or_none()

    if not report:
        return None

    doctor = None
    if report.ordered_by:
        doctor = (
            await db.execute(select(Doctor).where(Doctor.id == report.ordered_by))
        ).scalar_one_or_none()

    hospital = None
    if report.hospital_id:
        hospital = (
            await db.execute(select(Hospital).where(Hospital.id == report.hospital_id))
        ).scalar_one_or_none()

    return {
        "id": report.id,
        "patient_id": report.patient_id,
        "panel_name": report.panel_name,
        "panel_name_hi": report.panel_name_hi,
        "status": report.status.value,
        "report_date": report.report_date,
        "has_critical": report.has_critical,
        "released_at": report.released_at,
        "ordered_by_name": doctor.full_name if doctor else None,
        "hospital_name": hospital.name_en if hospital else None,
        "result_items": [
            {
                "id": item.id,
                "loinc_code": item.loinc_code,
                "test_name_en": item.test_name_en,
                "test_name_hi": item.test_name_hi,
                "value": item.value,
                "unit": item.unit,
                "reference_min": item.reference_min,
                "reference_max": item.reference_max,
                "status": item.status.value,
                "method": item.method,
            }
            for item in report.result_items
        ],
        "summary": {
            "id": report.summary.id,
            "summary_en": report.summary.summary_en,
            "summary_hi": report.summary.summary_hi,
            "generated_at": report.summary.generated_at,
        }
        if report.summary
        else None,
    }


async def mark_viewed(report_id: UUID, db: AsyncSession) -> bool:
    report = (
        await db.execute(select(LabReport).where(LabReport.id == report_id))
    ).scalar_one_or_none()
    if not report:
        return False
    if report.status == LabReportStatus.released:
        report.status = LabReportStatus.viewed
        await db.commit()
    return True


async def get_trending(
    patient_id: UUID, loinc_code: str, db: AsyncSession
) -> dict[str, Any] | None:
    items = (
        await db.execute(
            select(LabResultItem, LabReport)
            .join(LabReport, LabResultItem.lab_report_id == LabReport.id)
            .where(
                LabReport.patient_id == patient_id,
                LabResultItem.loinc_code == loinc_code,
                LabReport.status.in_([
                    LabReportStatus.released.value,
                    LabReportStatus.viewed.value,
                ]),
            )
            .order_by(LabReport.report_date.asc())
        )
    ).all()

    if not items:
        return None

    first = items[0]
    return {
        "test_name_en": first.LabResultItem.test_name_en,
        "test_name_hi": first.LabResultItem.test_name_hi,
        "loinc_code": loinc_code,
        "unit": first.LabResultItem.unit,
        "reference_min": first.LabResultItem.reference_min,
        "reference_max": first.LabResultItem.reference_max,
        "data_points": [
            {
                "date": r.LabReport.report_date,
                "value": r.LabResultItem.value,
                "status": r.LabResultItem.status.value,
            }
            for r in items
        ],
    }
