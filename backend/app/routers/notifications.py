"""Notification endpoints — in-app notification management.

- ``GET  /api/notifications/{user_id}``              — list notifications
- ``GET  /api/notifications/{user_id}/unread-count``  — unread badge count
- ``POST /api/notifications/{notification_id}/read``  — mark single as read
- ``POST /api/notifications/{user_id}/read-all``      — mark all as read
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.notification import NotificationListResponse
from app.services import notification_service

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("/{user_id}", response_model=NotificationListResponse)
async def list_notifications(
    user_id: UUID,
    read: bool | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> NotificationListResponse:
    data = await notification_service.get_notifications(user_id, db, read, page, size)
    return NotificationListResponse(**data)


@router.get("/{user_id}/unread-count")
async def unread_count(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    count = await notification_service.get_unread_count(user_id, db)
    return {"unread_count": count}


@router.post("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_read(
    notification_id: UUID,
    user_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
) -> None:
    ok = await notification_service.mark_read(notification_id, user_id, db)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")


@router.post("/{user_id}/read-all", status_code=status.HTTP_204_NO_CONTENT)
async def mark_all_read(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    await notification_service.mark_all_read(user_id, db)
