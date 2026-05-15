"""Hospital listing and detail endpoints.

Public routes for the hospital directory:

- ``GET  /api/hospitals``        — all hospitals, ordered by city then name.
- ``GET  /api/hospitals/{slug}`` — single hospital by URL slug.

These endpoints read directly from the ORM (no dedicated service layer)
because the query logic is trivial.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.hospital import Hospital
from app.schemas.hospital import HospitalDetail, HospitalSummary

router = APIRouter(prefix="/api/hospitals", tags=["hospitals"])


@router.get("", response_model=list[HospitalSummary])
async def list_hospitals(db: AsyncSession = Depends(get_db)) -> list[HospitalSummary]:
    rows = list(
        (await db.execute(select(Hospital).order_by(Hospital.city, Hospital.name_en))).scalars().all()
    )
    return [HospitalSummary.model_validate(h) for h in rows]


@router.get("/{slug}", response_model=HospitalDetail)
async def get_hospital(slug: str, db: AsyncSession = Depends(get_db)) -> HospitalDetail:
    hosp = (
        await db.execute(select(Hospital).where(Hospital.slug == slug))
    ).scalar_one_or_none()
    if not hosp:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hospital not found")
    return HospitalDetail.model_validate(hosp)
