"""Notification service — in-app and SMS notification management."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import (
    Notification,
    NotificationChannel,
    NotificationEventType,
    NotificationStatus,
)

log = structlog.get_logger()


async def get_notifications(
    user_id: UUID,
    db: AsyncSession,
    read: bool | None = None,
    page: int = 1,
    size: int = 20,
) -> dict[str, Any]:
    q = select(Notification).where(Notification.user_id == user_id)
    if read is True:
        q = q.where(Notification.read_at.is_not(None))
    elif read is False:
        q = q.where(Notification.read_at.is_(None))

    total = (
        await db.execute(
            select(func.count(Notification.id)).where(Notification.user_id == user_id)
        )
    ).scalar() or 0

    unread_count = (
        await db.execute(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.read_at.is_(None),
            )
        )
    ).scalar() or 0

    q = q.order_by(Notification.created_at.desc()).offset((page - 1) * size).limit(size)
    rows = (await db.execute(q)).scalars().all()

    return {
        "notifications": [
            {
                "id": n.id,
                "event_type": n.event_type.value,
                "channel": n.channel.value,
                "title_en": n.title_en,
                "title_hi": n.title_hi,
                "message_en": n.message_en,
                "message_hi": n.message_hi,
                "status": n.status.value,
                "sent_at": n.sent_at,
                "read_at": n.read_at,
                "action_url": n.action_url,
                "metadata": n.extra_data,
                "created_at": n.created_at,
            }
            for n in rows
        ],
        "unread_count": unread_count,
        "total": total,
    }


async def mark_read(notification_id: UUID, user_id: UUID, db: AsyncSession) -> bool:
    notif = (
        await db.execute(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if not notif:
        return False
    notif.read_at = datetime.now(timezone.utc)
    notif.status = NotificationStatus.read
    await db.commit()
    return True


async def mark_all_read(user_id: UUID, db: AsyncSession) -> int:
    rows = (
        await db.execute(
            select(Notification).where(
                Notification.user_id == user_id,
                Notification.read_at.is_(None),
            )
        )
    ).scalars().all()

    now = datetime.now(timezone.utc)
    for n in rows:
        n.read_at = now
        n.status = NotificationStatus.read
    await db.commit()
    return len(rows)


async def get_unread_count(user_id: UUID, db: AsyncSession) -> int:
    return (
        await db.execute(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.read_at.is_(None),
            )
        )
    ).scalar() or 0


def enqueue_notification(
    db: AsyncSession,
    *,
    user_id: UUID,
    event_type: str,
    title_en: str,
    message_en: str,
    title_hi: str | None = None,
    message_hi: str | None = None,
    action_url: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> Notification:
    """Add an in-app notification to the caller's session **without committing**.

    Lets HR mutations (leave decision, payroll finalise) emit a notification
    atomically inside their own transaction, and lets the alert-scanner job
    batch many notifications into a single commit. Caller owns the commit.
    """
    notif = Notification(
        user_id=user_id,
        event_type=NotificationEventType(event_type),
        channel=NotificationChannel.in_app,
        title_en=title_en,
        title_hi=title_hi,
        message_en=message_en,
        message_hi=message_hi,
        status=NotificationStatus.sent,
        sent_at=datetime.now(timezone.utc),
        action_url=action_url,
        extra_data=metadata,
    )
    db.add(notif)
    return notif


async def create_notification(
    user_id: UUID,
    event_type: str,
    title_en: str,
    message_en: str,
    db: AsyncSession,
    title_hi: str | None = None,
    message_hi: str | None = None,
    action_url: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> Notification:
    notif = enqueue_notification(
        db,
        user_id=user_id,
        event_type=event_type,
        title_en=title_en,
        message_en=message_en,
        title_hi=title_hi,
        message_hi=message_hi,
        action_url=action_url,
        metadata=metadata,
    )
    await db.commit()
    await db.refresh(notif)
    log.info("notification_created", user_id=str(user_id), event_type=event_type)

    # Aria-on-WhatsApp Phase 5/6 — mirror eligible *patient* notifications onto
    # the WhatsApp channel. Registry-gated (only mapped event types; never
    # critical_lab_value) and best-effort. As of Phase 6 this *enqueues* a
    # durable outbound-queue row (DB-only, instant) rather than sending inline —
    # a background worker drains it — so no Meta HTTP call sits on this request's
    # latency path and a WhatsApp problem can't break the in-app notification
    # that already committed above. Lazy import avoids an import cycle.
    from app.services import whatsapp_dispatch_service

    await whatsapp_dispatch_service.enqueue_for_event(
        db,
        user_id=user_id,
        event_type=event_type,
        action_url=action_url,
        metadata=metadata,
    )
    return notif
