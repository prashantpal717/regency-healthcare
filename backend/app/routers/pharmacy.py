"""Pharmacy portal endpoints — prescription queue and dispensing workflow.

- ``GET   /api/pharmacy/queue``                       — pharmacy queue
- ``PATCH /api/pharmacy/fulfillments/{id}/status``    — update fulfillment
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services import prescription_service

router = APIRouter(prefix="/api/pharmacy", tags=["pharmacy"])


@router.get("/queue")
async def pharmacy_queue(
    hospital_id: UUID | None = Query(None),
    fulfillment_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await prescription_service.get_pharmacy_queue(db, hospital_id, fulfillment_status, page, size)


@router.patch("/fulfillments/{fulfillment_id}/status", status_code=status.HTTP_204_NO_CONTENT)
async def update_fulfillment(
    fulfillment_id: UUID,
    new_status: str = Body(..., embed=True),
    db: AsyncSession = Depends(get_db),
) -> None:
    ok = await prescription_service.update_fulfillment_status(fulfillment_id, new_status, db)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fulfillment not found")
