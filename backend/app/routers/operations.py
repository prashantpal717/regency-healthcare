"""Operations dashboard endpoints for hospital administrators.

- ``GET /api/operations/dashboard``        — combined command-centre payload
  (metrics + alerts + department loads + network band) in the frontend's
  wire shape.
- ``GET /api/operations/metrics``          — KPI cards for a facility.
- ``GET /api/operations/alerts``           — active AI-generated alerts.
- ``GET /api/operations/department-load``  — per-department patient load bars.
- ``GET /api/operations/stats``            — platform-wide aggregate stats.
- ``GET /api/operations/facilities``       — facility picker list.

All endpoints require a ``facility_id`` query parameter (except
``/stats`` and ``/facilities`` which are platform-scoped).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.operations import (
    AlertCard,
    DepartmentLoadItem,
    FacilityInfo,
    MetricCard,
    OperationsDashboard,
    PlatformStats,
)
from app.services import operations_service

router = APIRouter(prefix="/api/operations", tags=["operations"])


@router.get("/dashboard", response_model=OperationsDashboard)
async def get_dashboard(
    facility_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
) -> OperationsDashboard:
    """Combined command-centre payload: KPI metrics, active alerts and
    department loads for the facility plus the cross-facility network band —
    one request per refresh instead of three. Shapes match the frontend
    ``OpsDashboardData`` contract (``key``/``trend``/``severity`` naming).
    """
    data = await operations_service.get_dashboard(facility_id, db)
    return OperationsDashboard(**data)


@router.get("/metrics", response_model=list[MetricCard])
async def get_metrics(
    facility_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
) -> list[MetricCard]:
    rows = await operations_service.get_metrics(facility_id, db)
    return [MetricCard.model_validate(r) for r in rows]


@router.get("/alerts", response_model=list[AlertCard])
async def get_alerts(
    facility_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
) -> list[AlertCard]:
    rows = await operations_service.get_alerts(facility_id, db)
    return [AlertCard.model_validate(r) for r in rows]


@router.get("/department-load", response_model=list[DepartmentLoadItem])
async def get_department_load(
    facility_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
) -> list[DepartmentLoadItem]:
    rows = await operations_service.get_department_load(facility_id, db)
    return [DepartmentLoadItem.model_validate(r) for r in rows]


@router.get("/stats", response_model=PlatformStats)
async def get_platform_stats(db: AsyncSession = Depends(get_db)) -> PlatformStats:
    stats = await operations_service.get_platform_stats(db)
    return PlatformStats(**stats)


@router.get("/facilities", response_model=list[FacilityInfo])
async def get_facilities(db: AsyncSession = Depends(get_db)) -> list[FacilityInfo]:
    rows = await operations_service.get_facilities(db)
    return [FacilityInfo.model_validate(r) for r in rows]
