"""Sweep-driven outbound reminders for Aria-on-WhatsApp (Phase 5).

Three scheduler-driven Utility reminders that have no natural in-app
notification trigger to hang off, so a periodic sweep detects newly-eligible
entities and sends each once over WhatsApp:

    billing_reminder  — an invoice that is past its due date and still owes a
                        balance → deep link to the portal pay screen.
    refill_reminder   — an active medication flagged ``refill_due`` → deep link
                        to the medications screen (no drug name in the body).
    pharmacy_ready    — a prescription fulfilment that reached ``ready`` →
                        deep link to the prescriptions screen.

Driven by ``tasks.whatsapp_outbound``'s scheduler tick. Each use case is sent
WhatsApp-only via ``whatsapp_outbound_service.send_use_case`` (the same
registry / opt-out / audit path the notification-driven use cases use) — these
deliberately do *not* create in-app Notification rows, keeping the change
purely additive on the WhatsApp channel.

Idempotency + backfill safety
-----------------------------
Each handled ``(use_case, entity)`` pair claims a row in
``whatsapp_outbound_dispatches`` (:class:`WhatsAppOutboundDispatch`); the
candidate queries exclude any entity that already has one, so a reminder is
sent exactly once. On top of that, every candidate query is **time-bounded**
to entities that became eligible recently (``due_date`` within
``WHATSAPP_BILLING_REMINDER_LOOKBACK_DAYS``; ``ready_at`` within
``WHATSAPP_PHARMACY_READY_LOOKBACK_HOURS``; medications touched within
``WHATSAPP_REFILL_REMINDER_LOOKBACK_DAYS``) so enabling the feature never
blasts a backlog of historical rows on the first sweep.

All eligibility/recency comparisons run in SQL (not Python), so this sweep is
unaffected by the SQLite tz-naive vs tz-aware comparison pitfall that the
no-show sweep's Python-side checks hit in the test DB.

Refill recency caveat: ``Medication`` has no "flagged refill_due at" timestamp,
so recency is approximated by ``updated_at``. A medication flagged long ago and
never touched since falls outside the window — acceptable for the MVP; a
dedicated timestamp column is the clean follow-up.

DPDP: drug names and line-item detail never enter a WhatsApp body (see the
per-use-case builders in ``whatsapp_outbound_service``); only a balance amount
(billing) and a secure deep link travel in the message. Each actual send is
audited by ``whatsapp_outbound_service``; the dispatch ledger row is the
idempotency record.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.invoice import Invoice, InvoiceStatus
from app.models.medication import Medication, MedicationStatus
from app.models.patient import Patient
from app.models.prescription import (
    FulfillmentStatus,
    Prescription,
    PrescriptionFulfillment,
)
from app.models.whatsapp_outbound_dispatch import WhatsAppOutboundDispatch
from app.services import whatsapp_outbound_service
from app.services.whatsapp_outbound_service import (
    EVENT_BILLING_REMINDER,
    EVENT_PHARMACY_READY,
    EVENT_REFILL_REMINDER,
)

log = structlog.get_logger()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today() -> date:
    return _now().date()


def _rupees(paise: int) -> str:
    """Format integer paise (the billing money unit) as a rupee amount string."""
    return f"{paise / 100:,.2f}"


def _already_dispatched(use_case: str, entity_id_col: object):
    """Correlated EXISTS for an entity that already has a dispatch ledger row."""
    return (
        select(WhatsAppOutboundDispatch.id)
        .where(
            WhatsAppOutboundDispatch.use_case == use_case,
            WhatsAppOutboundDispatch.entity_id == entity_id_col,
        )
        .exists()
    )


async def _emit(
    db: AsyncSession,
    *,
    use_case: str,
    entity_id: object,
    patient_id: object,
    action_url: str,
    metadata: dict | None = None,
) -> bool:
    """Claim idempotency, then best-effort send. Returns ``True`` iff sent.

    The dispatch row is claimed (flushed) *before* the send so a crash
    mid-send never re-sends on the next sweep — the same claim-then-send
    discipline the no-show check uses. The row is written even when the send
    is skipped (no contactable number / opted out) so the entity is never
    re-scanned.
    """
    dispatch = WhatsAppOutboundDispatch(
        use_case=use_case,
        entity_id=entity_id,
        patient_id=patient_id,
        status="skipped",
    )
    db.add(dispatch)
    await db.flush()

    patient = await db.get(Patient, patient_id)
    msg = None
    if patient is not None:
        msg = await whatsapp_outbound_service.send_use_case(
            db,
            patient=patient,
            event_type=use_case,
            action_url=action_url,
            metadata=metadata,
        )
    if msg is not None:
        dispatch.status = "sent"
        dispatch.wa_id = msg.wa_id

    await db.commit()
    return msg is not None


async def _sweep_billing(db: AsyncSession) -> int:
    """Past-due invoices with an outstanding balance, within the lookback window."""
    today = _today()
    cutoff = today - timedelta(days=settings.WHATSAPP_BILLING_REMINDER_LOOKBACK_DAYS)
    invoices = (
        await db.execute(
            select(Invoice).where(
                Invoice.status.in_([InvoiceStatus.unpaid, InvoiceStatus.partial]),
                Invoice.due_date.is_not(None),
                Invoice.due_date < today,
                Invoice.due_date >= cutoff,
                (Invoice.total - Invoice.amount_paid) > 0,
                ~_already_dispatched(EVENT_BILLING_REMINDER, Invoice.id),
            )
        )
    ).scalars().all()

    count = 0
    for inv in invoices:
        try:
            balance = inv.total - inv.amount_paid
            if await _emit(
                db,
                use_case=EVENT_BILLING_REMINDER,
                entity_id=inv.id,
                patient_id=inv.patient_id,
                action_url="/portal/billing",
                metadata={"amount_label": _rupees(balance), "invoice_id": str(inv.id)},
            ):
                count += 1
        except Exception:
            await db.rollback()
            log.exception("whatsapp_billing_reminder_failed", invoice_id=str(inv.id))
    return count


async def _sweep_refill(db: AsyncSession) -> int:
    """Active medications flagged refill_due, touched within the lookback window."""
    cutoff = _now() - timedelta(days=settings.WHATSAPP_REFILL_REMINDER_LOOKBACK_DAYS)
    meds = (
        await db.execute(
            select(Medication).where(
                Medication.status == MedicationStatus.active,
                Medication.refill_due.is_(True),
                Medication.updated_at >= cutoff,
                ~_already_dispatched(EVENT_REFILL_REMINDER, Medication.id),
            )
        )
    ).scalars().all()

    count = 0
    for med in meds:
        try:
            if await _emit(
                db,
                use_case=EVENT_REFILL_REMINDER,
                entity_id=med.id,
                patient_id=med.patient_id,
                action_url="/portal/medications",
                metadata={"medication_id": str(med.id)},
            ):
                count += 1
        except Exception:
            await db.rollback()
            log.exception("whatsapp_refill_reminder_failed", medication_id=str(med.id))
    return count


async def _sweep_pharmacy(db: AsyncSession) -> int:
    """Fulfilments that reached ``ready`` within the lookback window."""
    cutoff = _now() - timedelta(hours=settings.WHATSAPP_PHARMACY_READY_LOOKBACK_HOURS)
    rows = (
        await db.execute(
            select(PrescriptionFulfillment.id, Prescription.patient_id)
            .join(Prescription, Prescription.id == PrescriptionFulfillment.prescription_id)
            .where(
                PrescriptionFulfillment.status == FulfillmentStatus.ready,
                PrescriptionFulfillment.ready_at.is_not(None),
                PrescriptionFulfillment.ready_at >= cutoff,
                ~_already_dispatched(EVENT_PHARMACY_READY, PrescriptionFulfillment.id),
            )
        )
    ).all()

    count = 0
    for fulfillment_id, patient_id in rows:
        try:
            if await _emit(
                db,
                use_case=EVENT_PHARMACY_READY,
                entity_id=fulfillment_id,
                patient_id=patient_id,
                action_url="/portal/prescriptions",
                metadata={"fulfillment_id": str(fulfillment_id)},
            ):
                count += 1
        except Exception:
            await db.rollback()
            log.exception("whatsapp_pharmacy_ready_failed", fulfillment_id=str(fulfillment_id))
    return count


async def run_outbound_sweep(db: AsyncSession) -> dict[str, int]:
    """Run one pass of all three sweep-driven reminder use cases.

    Called by ``tasks.whatsapp_outbound``. Each use case is isolated — one
    failing entity rolls back only itself (per-row try/except), and one failing
    use case does not block the others.
    """
    counts = {"billing": 0, "refill": 0, "pharmacy": 0}
    for key, fn in (
        ("billing", _sweep_billing),
        ("refill", _sweep_refill),
        ("pharmacy", _sweep_pharmacy),
    ):
        try:
            counts[key] = await fn(db)
        except Exception:
            await db.rollback()
            log.exception("whatsapp_outbound_sweep_use_case_failed", use_case=key)
    return counts
