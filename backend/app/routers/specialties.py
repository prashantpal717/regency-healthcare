"""Specialty listing endpoints.

Public routes for the specialties page:

- ``GET  /api/specialties``        — all specialties with live doctor counts.
- ``GET  /api/specialties/{slug}`` — single specialty by URL slug.

Doctor counts are computed with a group-by query rather than stored on
the model, so they always reflect the current active-doctor state.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.doctor import Doctor
from app.models.specialty import Specialty
from app.schemas.specialty import SpecialtyDetail, SpecialtySummary

router = APIRouter(prefix="/api/specialties", tags=["specialties"])


@router.get("", response_model=list[SpecialtySummary])
async def list_specialties(db: AsyncSession = Depends(get_db)) -> list[SpecialtySummary]:
    rows = list(
        (
            await db.execute(select(Specialty).order_by(Specialty.sort_order, Specialty.name_en))
        ).scalars().all()
    )
    # Attach doctor counts
    counts_rows = (
        await db.execute(
            select(Doctor.specialty_id, func.count(Doctor.id))
            .where(Doctor.is_active.is_(True))
            .group_by(Doctor.specialty_id)
        )
    ).all()
    count_map = {r[0]: r[1] for r in counts_rows}

    result = []
    for s in rows:
        d = SpecialtySummary.model_validate(s)
        d.doctor_count = count_map.get(s.id, 0)
        result.append(d)
    return result


@router.get("/{slug}", response_model=SpecialtyDetail)
async def get_specialty(slug: str, db: AsyncSession = Depends(get_db)) -> SpecialtyDetail:
    spec = (
        await db.execute(select(Specialty).where(Specialty.slug == slug))
    ).scalar_one_or_none()
    if not spec:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Specialty not found")
    return SpecialtyDetail.model_validate(spec)
