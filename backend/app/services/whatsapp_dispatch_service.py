"""Background outbound dispatcher for Aria-on-WhatsApp (Phase 6).

The enqueue/worker half of the notification-driven WhatsApp fan-out (the send
half — registry, builders, :func:`whatsapp_outbound_service.send_use_case` —
lives in ``whatsapp_outbound_service``).

:func:`enqueue_for_event`
    Called by ``notification_service.create_notification``. Registry-gated and
    DB-only: it resolves the patient and writes one
    :class:`WhatsAppOutboundQueue` row, so the triggering request (a lab-staff
    report release, a patient booking) never waits on a Meta HTTP call. Best
    effort — a queue problem never breaks the in-app notification that already
    committed.

:func:`process_queue`
    Run by ``tasks.whatsapp_dispatch`` on a short interval. Drains due
    ``pending`` rows and sends each via ``send_use_case(raise_on_error=True)``:

        msg returned  → ``sent``
        None returned → ``skipped`` (terminal: no number / opted out / unmapped)
        raised        → transient → ``attempts`` bumped + exponential backoff,
                        or ``dead`` once ``WHATSAPP_DISPATCH_MAX_ATTEMPTS`` is hit

    Each row commits independently, so one bad row never blocks the batch — the
    same per-row isolation the sweeps use. This worker is the natural single
    throttle point for Meta's messaging-tier limits (a future refinement; the
    batch limit already bounds per-tick volume).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.patient import Patient
from app.models.whatsapp_outbound_queue import WhatsAppOutboundQueue
from app.services import whatsapp_outbound_service

log = structlog.get_logger()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _backoff_seconds(attempts: int) -> int:
    """Exponential backoff: base · 2^(attempts-1), so 1st retry waits one base."""
    base = settings.WHATSAPP_DISPATCH_BACKOFF_BASE_SECONDS
    return base * (2 ** max(0, attempts - 1))


async def enqueue_for_event(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    event_type: str,
    action_url: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> Optional[WhatsAppOutboundQueue]:
    """Queue a WhatsApp send for an eligible patient notification. Best-effort.

    Returns the queued row, or ``None`` when nothing was queued — a
    non-mirrored event (registry-gated, the common case, zero cost), a
    notification whose target user is not a patient, or any error (swallowed so
    the already-committed in-app notification is never affected).
    """
    if not whatsapp_outbound_service.is_whatsapp_event(event_type):
        return None  # not a WhatsApp-mirrored event — the common case

    try:
        patient = (
            await db.execute(select(Patient).where(Patient.user_id == user_id))
        ).scalars().first()
        if patient is None:
            return None  # not a patient (e.g. a doctor/staff notification)

        row = WhatsAppOutboundQueue(
            patient_id=patient.id,
            event_type=event_type,
            action_url=action_url,
            payload=metadata or {},
            status="pending",
            attempts=0,
            next_attempt_at=_now(),
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return row
    except Exception as exc:  # noqa: BLE001 — never break the notification path
        log.warning("whatsapp_enqueue_failed", event_type=event_type, error=str(exc))
        return None


async def process_queue(db: AsyncSession) -> dict[str, int]:
    """Drain due ``pending`` rows. Returns counts by outcome.

    Called every ``WHATSAPP_DISPATCH_INTERVAL_SECONDS`` by
    ``tasks.whatsapp_dispatch``.
    """
    now = _now()
    counts = {"sent": 0, "skipped": 0, "retried": 0, "dead": 0}

    rows = (
        await db.execute(
            select(WhatsAppOutboundQueue)
            .where(
                WhatsAppOutboundQueue.status == "pending",
                WhatsAppOutboundQueue.next_attempt_at <= now,
            )
            .order_by(WhatsAppOutboundQueue.next_attempt_at)
            .limit(settings.WHATSAPP_DISPATCH_BATCH_LIMIT)
        )
    ).scalars().all()

    for row in rows:
        try:
            patient = await db.get(Patient, row.patient_id)
            if patient is None:
                row.status = "skipped"
                row.last_error = "patient_not_found"
                counts["skipped"] += 1
            else:
                msg = await whatsapp_outbound_service.send_use_case(
                    db,
                    patient=patient,
                    event_type=row.event_type,
                    action_url=row.action_url,
                    metadata=row.payload,
                    raise_on_error=True,
                )
                if msg is not None:
                    row.status = "sent"
                    counts["sent"] += 1
                else:
                    # Terminal no-send (no number / opted out / unmapped event).
                    row.status = "skipped"
                    counts["skipped"] += 1
            await db.commit()
        except Exception as exc:  # noqa: BLE001 — transient send failure → retry
            await db.rollback()
            row.attempts += 1
            row.last_error = str(exc)[:2000]
            if row.attempts >= settings.WHATSAPP_DISPATCH_MAX_ATTEMPTS:
                row.status = "dead"
                counts["dead"] += 1
                log.warning(
                    "whatsapp_dispatch_row_dead",
                    queue_id=str(row.id),
                    attempts=row.attempts,
                )
            else:
                row.next_attempt_at = now + timedelta(seconds=_backoff_seconds(row.attempts))
                counts["retried"] += 1
            await db.commit()

    if any(counts.values()):
        log.info("whatsapp_dispatch_processed", **counts)
    return counts
