"""Health record and report retrieval service.

Simple read-only lookups that join the recording / ordering doctor for
display names:

- ``get_record()`` — single ``HealthRecord`` with doctor info.
- ``get_report()`` — single ``Report`` with doctor info and findings.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.doctor import Doctor
from app.models.record import HealthRecord
from app.models.report import Report


async def get_record(record_id: UUID, db: AsyncSession) -> dict | None:
    row = (
        await db.execute(
            select(HealthRecord, Doctor)
            .outerjoin(Doctor, HealthRecord.recorded_by == Doctor.id)
            .where(HealthRecord.id == record_id)
        )
    ).one_or_none()
    if not row:
        return None
    return {
        "id": row.HealthRecord.id,
        "record_type": row.HealthRecord.record_type.value,
        "title": row.HealthRecord.title,
        "description": row.HealthRecord.description,
        "recorded_date": row.HealthRecord.recorded_date,
        "recorded_by_name": row.Doctor.full_name if row.Doctor else "",
    }


async def get_report(report_id: UUID, db: AsyncSession) -> dict | None:
    row = (
        await db.execute(
            select(Report, Doctor)
            .outerjoin(Doctor, Report.ordered_by == Doctor.id)
            .where(Report.id == report_id)
        )
    ).one_or_none()
    if not row:
        return None
    return {
        "id": row.Report.id,
        "report_type": row.Report.report_type,
        "report_date": row.Report.report_date,
        "status": row.Report.status.value,
        "findings": row.Report.findings,
        "summary_en": row.Report.summary_en,
        "summary_hi": row.Report.summary_hi,
        "ordered_by_name": row.Doctor.full_name if row.Doctor else "",
        "appointment_id": row.Report.appointment_id,
    }
