"""Operations dashboard service.

Data-access layer for the hospital admin portal:

- ``get_metrics()`` — KPI metric rows for a facility.
- ``get_alerts()`` — active AI-generated alerts for a facility.
- ``get_department_load()`` — per-department patient load percentages.
- ``get_platform_stats()`` — aggregate counts across all facilities
  (total patients, doctors, hospitals, specialties).
- ``get_facilities()`` — simple facility picker list.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.operations_metric import AIAlert, DepartmentLoad, OperationsMetric
from app.models.specialty import Specialty


async def get_metrics(facility_id: UUID, db: AsyncSession) -> list[OperationsMetric]:
    return list(
        (
            await db.execute(
                select(OperationsMetric).where(OperationsMetric.hospital_id == facility_id)
            )
        ).scalars().all()
    )


async def get_alerts(facility_id: UUID, db: AsyncSession) -> list[AIAlert]:
    return list(
        (
            await db.execute(
                select(AIAlert)
                .where(AIAlert.hospital_id == facility_id, AIAlert.is_active.is_(True))
                .order_by(AIAlert.generated_at.desc())
            )
        ).scalars().all()
    )


async def get_department_load(facility_id: UUID, db: AsyncSession) -> list[DepartmentLoad]:
    return list(
        (
            await db.execute(
                select(DepartmentLoad)
                .where(DepartmentLoad.hospital_id == facility_id)
                .order_by(DepartmentLoad.department_name)
            )
        ).scalars().all()
    )


async def get_platform_stats(db: AsyncSession) -> dict[str, Any]:
    total_doctors = (await db.execute(select(func.count()).select_from(Doctor).where(Doctor.is_active.is_(True)))).scalar() or 0
    total_facilities = (await db.execute(select(func.count()).select_from(Hospital))).scalar() or 0
    total_specialties = (await db.execute(select(func.count()).select_from(Specialty))).scalar() or 0
    total_cities = (await db.execute(select(func.count(Hospital.city.distinct())))).scalar() or 0
    nabh = (await db.execute(select(func.count()).select_from(Hospital).where(Hospital.nabh_accredited.is_(True)))).scalar() or 0

    min_year = (await db.execute(select(func.min(Hospital.established_year)))).scalar() or 1995
    from datetime import date
    years = date.today().year - min_year

    return {
        "total_doctors": int(total_doctors),
        "total_facilities": int(total_facilities),
        "years_of_trust": int(years),
        "total_specialties": int(total_specialties),
        "total_cities": int(total_cities),
        "nabh_accredited": int(nabh),
    }


async def get_facilities(db: AsyncSession) -> list[Hospital]:
    return list(
        (await db.execute(select(Hospital).order_by(Hospital.city))).scalars().all()
    )
