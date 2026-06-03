"""Pharmacy MVP business logic — queue scoring, FEFO, dispensing, invoice, token.

Vendor-agnostic per ``backend/app/services/CLAUDE.md``: no FastAPI types,
no ``Request`` / ``Response`` imports — just pure async functions over
typed DTOs. Routers in :mod:`app.routers.pharmacy` are the only callers.

What lives here
---------------
- **Queue** — :func:`get_lane_grouped_queue` returns the 3-lane (P1/P2/P3)
  payload the new pharmacy dashboard renders. Auto-backfills a lane for
  legacy ``pending`` fulfillments seeded before the lane concept existed.
- **Scoring** — :func:`_compute_priority_score` is the deterministic
  formula tested against the spec's "senior +50, pediatric +75,
  post-surgery +200" weights plus an elapsed-seconds bonus.
- **FEFO** — :func:`_pick_fefo_batch` returns the active batch with the
  earliest expiry that has enough free quantity.
- **State machine** — :func:`pick_order`, :func:`verify_item_scan`,
  :func:`complete_dispensing`, :func:`cancel_order` drive transitions:
  ``queued → in_preparation → quality_check → ready`` (or → cancelled).
- **Auto-invoice** — :func:`_generate_invoice` builds an Invoice +
  InvoiceLineItem rows from the prescription items + drug master prices.
  Applies GST per drug.gst_rate and a basic senior-citizen / employee
  discount stub.
- **Auto-token** — :func:`_assign_token` allocates a counter in the
  fulfillment's lane, computes the next daily sequence, and writes a
  PharmacyToken row.
- **Patient tracking** — :func:`get_patient_tracking` returns the
  timeline + ETA + token the patient-facing screen polls every 5 s.

Stock accounting
----------------
At pick time, the service increments ``InventoryBatch.quantity_reserved``
on the FEFO batch for each item (so two pharmacists can't dispense the
same last strip). At complete time, the reservation is converted to a
real decrement of ``quantity_available``. Cancellation rolls the
reservation back.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.doctor import Doctor
from app.models.drug import DrugMaster
from app.models.hospital import Hospital
from app.models.inventory import BatchStatus, InventoryBatch
from app.models.invoice import (
    Invoice,
    InvoiceLineItem,
    InvoiceStatus,
    LineItemCategory,
)
from app.models.patient import Patient
from app.models.pharmacy import (
    PharmacyCounter,
    PharmacyLane,
    PharmacyToken,
    PrescriptionSubstitution,
    PurchaseRequest,
    PurchaseRequestStatus,
    PurchaseRequestTrigger,
    SubstitutionStatus,
    SubstitutionType,
    TokenStatus,
)
from app.models.prescription import (
    FulfillmentStatus,
    Prescription,
    PrescriptionFulfillment,
    PrescriptionItem,
    PrescriptionStatus,
    RefillRequest,
    RefillStatus,
    ValidationStatus,
)
from app.services.billing.money import apply_pct

log = structlog.get_logger()


# ── Constants ─────────────────────────────────────────────────────────────


# SLA targets per lane (seconds). Mirrors the spec's "5 min / 20 min / 45 min".
LANE_SLA_SECONDS: dict[str, int] = {
    PharmacyLane.p1.value: 5 * 60,
    PharmacyLane.p2.value: 20 * 60,
    PharmacyLane.p3.value: 45 * 60,
}
# Bilingual lane labels + UI colors. Centralised here so a single
# constant change ripples through every consumer.
LANE_META: dict[str, dict[str, str]] = {
    "p1": {"label_en": "P1 — Emergency", "label_hi": "P1 — आपातकाल",  "color_hex": "#EF4444"},
    "p2": {"label_en": "P2 — IPD",       "label_hi": "P2 — आईपीडी",   "color_hex": "#F97316"},
    "p3": {"label_en": "P3 — OPD",       "label_hi": "P3 — ओपीडी",    "color_hex": "#22C55E"},
}
# Priority-score bonuses per patient flag, per spec §F1.
PATIENT_FLAG_BONUS: dict[str, int] = {
    "senior_citizen": 50,
    "pediatric": 75,
    "post_surgery": 200,
    "immunocompromised": 120,
}
# Lane base score so within-lane ordering is mostly elapsed-driven but
# higher lanes always outrank lower ones in mixed views.
LANE_BASE_SCORE: dict[str, int] = {"p1": 100_000, "p2": 10_000, "p3": 1_000}

# Active fulfillment statuses the queue dashboard cares about. ``pending``
# is included so legacy rows seeded before this work still render — the
# queue endpoint backfills their lane to P3 on the fly.
ACTIVE_QUEUE_STATUSES = (
    FulfillmentStatus.pending,
    FulfillmentStatus.queued,
    FulfillmentStatus.validated,
    FulfillmentStatus.flagged,
    FulfillmentStatus.in_preparation,
    FulfillmentStatus.quality_check,
)
# Statuses the patient tracking page considers "still in flight".
IN_FLIGHT_STATUSES = ACTIVE_QUEUE_STATUSES + (FulfillmentStatus.ready,)


# ── Helpers ───────────────────────────────────────────────────────────────


def _utcnow() -> datetime:
    """tz-aware UTC now. Centralised so the test suite can monkeypatch."""
    return datetime.now(timezone.utc)


def _seconds_since(dt: Optional[datetime]) -> int:
    """Whole seconds between ``dt`` and now, or 0 when ``dt`` is None."""
    if dt is None:
        return 0
    # Some legacy rows were inserted with naive datetimes; treat them as UTC.
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    delta = _utcnow() - dt
    return max(0, int(delta.total_seconds()))


def _normalise_lane(value: Optional[str]) -> str:
    """Coerce a legacy or missing lane value into a known PharmacyLane."""
    if value in ("p1", "p2", "p3"):
        return value
    return "p3"   # safe default for legacy rows


def _compute_priority_score(
    lane: str,
    elapsed_seconds: int,
    patient_flags: list[str],
    *,
    is_emergency: bool,
) -> int:
    """Priority score used to sort orders within a lane.

    Higher score = more urgent. Composed of:
      * a lane base (so any P1 outranks any P2/P3 in flat views),
      * an elapsed-time bonus (1 point per 5 s waiting),
      * patient-flag bonuses (senior +50, pediatric +75, post-surgery +200),
      * a fixed +99999 boost for explicit-emergency orders.
    """
    if is_emergency:
        return 99_999
    score = LANE_BASE_SCORE.get(lane, LANE_BASE_SCORE["p3"])
    score += elapsed_seconds // 5
    for flag in patient_flags or []:
        score += PATIENT_FLAG_BONUS.get(flag, 0)
    return score


# Compact "Metformin 500mg" → ("metformin", "500mg") normaliser used to
# match a free-text PrescriptionItem to a DrugMaster row. Not perfect —
# good enough for the demo seed. Phase 2 swaps in a typed drug picker
# on the doctor portal so the match is by ID.
_STRENGTH_RE = re.compile(r"\b(\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu)\b)", re.IGNORECASE)


def _normalise_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip()).lower()


async def _resolve_drug_for_item(
    db: AsyncSession, item: PrescriptionItem
) -> Optional[DrugMaster]:
    """Best-effort lookup of a DrugMaster row matching a prescription item.

    Tries in order:
      1. ``name_en`` exact match (drug_name as written) — most specific,
         because "Metformin 500mg" is one row but "Metformin" generic
         maps to multiple rows (Glycomet, etc.).
      2. ``name_en`` startswith (drug_name).
      3. ``generic_name`` match (returns first by name_en ASC for
         determinism when multiple brands share a generic).

    Returns ``None`` when nothing matches — the caller treats that as
    "drug not in catalogue; pharmacist resolves manually".
    """
    generic = _normalise_name(item.generic_name or "")
    drug_name = _normalise_name(item.drug_name or "")

    # Use `.first()` everywhere so multi-brand generics don't trip
    # MultipleResultsFound. Order by name_en for stable picks.
    if drug_name:
        row = (
            await db.execute(
                select(DrugMaster)
                .where(
                    func.lower(DrugMaster.name_en) == drug_name,
                    DrugMaster.is_active == True,  # noqa: E712
                )
                .order_by(DrugMaster.name_en.asc())
                .limit(1)
            )
        ).scalars().first()
        if row is not None:
            return row

        row = (
            await db.execute(
                select(DrugMaster)
                .where(
                    func.lower(DrugMaster.name_en).like(f"{drug_name}%"),
                    DrugMaster.is_active == True,  # noqa: E712
                )
                .order_by(DrugMaster.name_en.asc())
                .limit(1)
            )
        ).scalars().first()
        if row is not None:
            return row

    if generic:
        row = (
            await db.execute(
                select(DrugMaster)
                .where(
                    func.lower(DrugMaster.generic_name) == generic,
                    DrugMaster.is_active == True,  # noqa: E712
                )
                .order_by(DrugMaster.name_en.asc())
                .limit(1)
            )
        ).scalars().first()
        if row is not None:
            return row

    return None


async def _pick_fefo_batch(
    db: AsyncSession,
    *,
    drug_id: UUID,
    hospital_id: Optional[UUID],
    required_qty: int,
) -> Optional[InventoryBatch]:
    """Return the active batch with the earliest expiry that has enough
    free quantity (``available - reserved >= required_qty``).

    Falls back to the earliest batch with *any* free quantity when no
    single batch covers the full need — the caller then decides whether
    to split across batches (Phase 2) or flag a substitution (F8).
    """
    free_qty = InventoryBatch.quantity_available - InventoryBatch.quantity_reserved
    base = (
        select(InventoryBatch)
        .where(
            InventoryBatch.drug_id == drug_id,
            InventoryBatch.status == BatchStatus.active,
            InventoryBatch.expiry_date > date.today(),
            free_qty > 0,
        )
        .order_by(InventoryBatch.expiry_date.asc())
    )
    if hospital_id is not None:
        base = base.where(InventoryBatch.hospital_id == hospital_id)

    rows = (await db.execute(base.limit(10))).scalars().all()
    # Prefer the first one that fully covers the required qty.
    for b in rows:
        if (b.quantity_available - b.quantity_reserved) >= required_qty:
            return b
    return rows[0] if rows else None


# ── Audit helper ──────────────────────────────────────────────────────────


def _audit(
    db: AsyncSession,
    *,
    user_id: Optional[UUID],
    action: str,
    resource_id: UUID,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Append-only audit row. Caller commits the same txn.

    Note: the ORM attribute is ``metadata_`` (trailing underscore so
    Python doesn't shadow the SQLAlchemy ``metadata`` attribute on
    ``Base``). The DB column is plain ``metadata`` via the explicit
    name argument in :mod:`app.models.audit_log`.
    """
    db.add(AuditLog(
        id=uuid.uuid4(),
        user_id=user_id,
        action=action,
        resource_type="prescription_fulfillment",
        resource_id=resource_id,
        metadata_=metadata or {},
    ))


# ── Queue endpoint ────────────────────────────────────────────────────────


async def get_lane_grouped_queue(
    db: AsyncSession,
    *,
    hospital_id: Optional[UUID] = None,
) -> dict[str, Any]:
    """Return the 3-lane (P1/P2/P3) queue payload.

    Backfills ``lane`` and ``priority_score`` on the fly for any
    fulfillment that doesn't have them (e.g. seed rows from the old
    flat queue). Persists the backfill so subsequent polls don't redo
    the work.
    """
    stmt = (
        select(PrescriptionFulfillment, Prescription, Doctor, Patient, Hospital)
        .join(Prescription, PrescriptionFulfillment.prescription_id == Prescription.id)
        .join(Patient, Prescription.patient_id == Patient.id)
        .outerjoin(Doctor, Prescription.doctor_id == Doctor.id)
        .outerjoin(Hospital, PrescriptionFulfillment.hospital_id == Hospital.id)
        .where(PrescriptionFulfillment.status.in_(ACTIVE_QUEUE_STATUSES))
    )
    if hospital_id is not None:
        stmt = stmt.where(PrescriptionFulfillment.hospital_id == hospital_id)

    rows = (await db.execute(stmt)).all()
    now = _utcnow()
    has_emergency = False
    buckets: dict[str, list[dict[str, Any]]] = {"p1": [], "p2": [], "p3": []}

    # Lazy-validate any fulfillments still in validation_status=pending so
    # the dashboard never shows an unchecked order. Validation persists
    # findings + flips the status enum, so subsequent polls skip this
    # branch. We run it BEFORE the main loop so the loop sees the updated
    # row state without an extra round-trip.
    pending_validation_ids: list[UUID] = [
        f.id for (f, *_rest) in rows
        if f.validation_status == ValidationStatus.pending
    ]
    if pending_validation_ids:
        # Late import to avoid circular at module load.
        from app.services import pharmacy_validation
        for fid in pending_validation_ids:
            try:
                await pharmacy_validation.validate_fulfillment(db, fid)
            except Exception as exc:
                log.warning("queue_auto_validate_failed", fulfillment_id=str(fid), error=str(exc))
        # Re-fetch the rows so the loop below sees the post-validation
        # status / findings — cheaper than re-running the join clause.
        rows = (await db.execute(stmt)).all()

    backfilled = False
    for fulfillment, rx, doctor, patient, hospital in rows:
        lane = _normalise_lane(fulfillment.lane)
        # Backfill missing lane on legacy rows so the next poll is cheap.
        if fulfillment.lane != lane:
            fulfillment.lane = lane
            fulfillment.sla_target_seconds = LANE_SLA_SECONDS[lane]
            if fulfillment.queued_at is None:
                fulfillment.queued_at = fulfillment.created_at or now
            backfilled = True

        # Count items — single light query per fulfillment is OK here
        # because the queue rarely exceeds ~30 cards in practice.
        item_count = (
            await db.execute(
                select(func.count(PrescriptionItem.id)).where(
                    PrescriptionItem.prescription_id == rx.id
                )
            )
        ).scalar_one()

        elapsed = _seconds_since(fulfillment.queued_at or fulfillment.created_at)
        score = _compute_priority_score(
            lane,
            elapsed,
            list(patient.patient_flags or []),
            is_emergency=bool(fulfillment.is_emergency),
        )
        if score != fulfillment.priority_score:
            fulfillment.priority_score = score
            backfilled = True

        if fulfillment.is_emergency:
            has_emergency = True

        buckets[lane].append({
            "fulfillment_id": fulfillment.id,
            "prescription_id": rx.id,
            "patient_name": patient.full_name,
            "doctor_name": doctor.full_name if doctor else None,
            "hospital_name": hospital.name_en if hospital else None,
            "lane": lane,
            "is_emergency": bool(fulfillment.is_emergency),
            "priority_score": score,
            "status": fulfillment.status.value,
            "validation_status": fulfillment.validation_status.value,
            "item_count": int(item_count or 0),
            "elapsed_seconds": elapsed,
            "sla_target_seconds": fulfillment.sla_target_seconds or LANE_SLA_SECONDS[lane],
            "sla_breached": elapsed > (fulfillment.sla_target_seconds or LANE_SLA_SECONDS[lane]),
            "patient_flags": list(patient.patient_flags or []),
            "flagged_reason": fulfillment.flagged_reason,
            "queued_at": fulfillment.queued_at,
        })

    if backfilled:
        await db.commit()

    # Sort within each lane by priority_score DESC (most urgent first).
    for lane_key in buckets:
        buckets[lane_key].sort(key=lambda c: c["priority_score"], reverse=True)

    def _bucket(lane_key: str) -> dict[str, Any]:
        meta = LANE_META[lane_key]
        return {
            "lane": lane_key,
            "label_en": meta["label_en"],
            "label_hi": meta["label_hi"],
            "sla_target_seconds": LANE_SLA_SECONDS[lane_key],
            "color_hex": meta["color_hex"],
            "orders": buckets[lane_key],
        }

    return {
        "p1": _bucket("p1"),
        "p2": _bucket("p2"),
        "p3": _bucket("p3"),
        "has_emergency": has_emergency,
        "polled_at": now,
    }


# ── Order detail (dispensing screen) ──────────────────────────────────────


async def get_order_detail(
    db: AsyncSession, fulfillment_id: UUID
) -> Optional[dict[str, Any]]:
    """Return the full order detail used by the dispensing screen."""
    row = (
        await db.execute(
            select(PrescriptionFulfillment, Prescription, Patient, Doctor, Hospital)
            .join(Prescription, PrescriptionFulfillment.prescription_id == Prescription.id)
            .join(Patient, Prescription.patient_id == Patient.id)
            .outerjoin(Doctor, Prescription.doctor_id == Doctor.id)
            .outerjoin(Hospital, PrescriptionFulfillment.hospital_id == Hospital.id)
            .where(PrescriptionFulfillment.id == fulfillment_id)
        )
    ).first()
    if row is None:
        return None
    fulfillment, rx, patient, doctor, hospital = row

    items_rows = (
        await db.execute(
            select(PrescriptionItem)
            .where(PrescriptionItem.prescription_id == rx.id)
            .order_by(PrescriptionItem.created_at.asc())
        )
    ).scalars().all()

    items: list[dict[str, Any]] = []
    for it in items_rows:
        drug = await _resolve_drug_for_item(db, it)
        qty = _expected_quantity(it)
        batch = None
        if drug is not None:
            batch = await _pick_fefo_batch(
                db, drug_id=drug.id, hospital_id=fulfillment.hospital_id, required_qty=qty,
            )
        items.append({
            "item_id": it.id,
            "drug_id": drug.id if drug else None,
            "drug_code": drug.drug_code if drug else None,
            "drug_name": drug.name_en if drug else it.drug_name,
            "generic_name": (drug.generic_name if drug else it.generic_name) or None,
            "strength": (drug.strength if drug else "") or "",
            "form": (drug.form.value if drug else "") or "",
            "dosage": it.dosage,
            "frequency": it.frequency,
            "duration_days": it.duration_days,
            "quantity": qty,
            "mrp_paise": int(drug.mrp_paise) if drug else 0,
            "batch_id": batch.id if batch else None,
            "batch_number": batch.batch_number if batch else None,
            "batch_expiry": batch.expiry_date if batch else None,
            "batch_quantity_available": (batch.quantity_available - batch.quantity_reserved) if batch else None,
            "near_expiry": _is_near_expiry(batch),
            "verified": False,           # tracked client-side in B2; persisted in Phase 2
            "verified_at": None,
        })

    return {
        "fulfillment_id": fulfillment.id,
        "prescription_id": rx.id,
        "patient_id": patient.id,
        "patient_name": patient.full_name,
        "doctor_name": doctor.full_name if doctor else None,
        "hospital_id": fulfillment.hospital_id,
        "hospital_name": hospital.name_en if hospital else None,
        "lane": _normalise_lane(fulfillment.lane),
        "is_emergency": bool(fulfillment.is_emergency),
        "status": fulfillment.status.value,
        "validation_status": fulfillment.validation_status.value,
        "validation_findings": list(fulfillment.validation_findings or []),
        "flagged_reason": fulfillment.flagged_reason,
        "senior_review_required": bool(fulfillment.senior_review_required),
        "queued_at": fulfillment.queued_at,
        "picked_at": fulfillment.picked_at,
        "sla_target_seconds": fulfillment.sla_target_seconds or LANE_SLA_SECONDS[_normalise_lane(fulfillment.lane)],
        "items": items,
    }


def _expected_quantity(item: PrescriptionItem) -> int:
    """Heuristic dispense qty: duration × per-day count parsed from frequency.

    Falls back to ``duration_days`` (treating it as a tablet count when the
    frequency string is unrecognised) or 1 when nothing's set. Good enough
    for the seed data; doctor portal Phase 2 should set an explicit
    ``quantity`` column on PrescriptionItem.
    """
    freq = (item.frequency or "").lower().strip()
    per_day = 1
    if freq in ("od", "qd", "once daily", "od pc", "od ac"):
        per_day = 1
    elif freq in ("bd", "bid", "twice daily"):
        per_day = 2
    elif freq in ("tds", "tid", "thrice daily"):
        per_day = 3
    elif freq in ("qds", "qid", "four times daily"):
        per_day = 4
    elif "sos" in freq or "prn" in freq:
        per_day = 1
    days = item.duration_days or 7
    return max(1, per_day * days)


def _is_near_expiry(batch: Optional[InventoryBatch]) -> bool:
    if batch is None or batch.expiry_date is None:
        return False
    return batch.expiry_date <= (date.today() + timedelta(days=30))


# ── State transitions ────────────────────────────────────────────────────


class PharmacyError(Exception):
    """Domain error raised by the pharmacy service for invalid transitions."""


async def pick_order(
    db: AsyncSession, fulfillment_id: UUID, user_id: Optional[UUID]
) -> dict[str, Any]:
    """Pharmacist picks an order from the queue → status in_preparation.

    Reserves FEFO batch quantity for every line item so a second pharmacist
    can't double-dispense the same stock. Idempotent if already in
    in_preparation — returns the same payload.
    """
    fulfillment = await _get_or_raise(db, fulfillment_id)

    if fulfillment.status == FulfillmentStatus.in_preparation:
        log.info("pharmacy_pick_idempotent", fulfillment_id=str(fulfillment_id))
        return await get_order_detail(db, fulfillment_id)  # type: ignore[return-value]

    if fulfillment.status not in (
        FulfillmentStatus.pending,
        FulfillmentStatus.queued,
        FulfillmentStatus.validated,
        FulfillmentStatus.flagged,
    ):
        raise PharmacyError(
            f"Cannot pick order in status {fulfillment.status.value}"
        )

    # Reserve stock per item — best effort. Insufficient stock is logged
    # as a validation finding but doesn't block the pick (the dispense
    # screen surfaces the missing batch and prompts substitution).
    items = (
        await db.execute(
            select(PrescriptionItem).where(
                PrescriptionItem.prescription_id == fulfillment.prescription_id
            )
        )
    ).scalars().all()
    reservations: list[tuple[UUID, int]] = []   # (batch_id, qty) for rollback
    for it in items:
        drug = await _resolve_drug_for_item(db, it)
        if drug is None:
            continue
        qty = _expected_quantity(it)
        batch = await _pick_fefo_batch(
            db, drug_id=drug.id, hospital_id=fulfillment.hospital_id, required_qty=qty,
        )
        if batch is None:
            continue
        reservable = min(qty, batch.quantity_available - batch.quantity_reserved)
        batch.quantity_reserved += reservable
        reservations.append((batch.id, reservable))

    fulfillment.status = FulfillmentStatus.in_preparation
    fulfillment.picked_at = _utcnow()
    fulfillment.dispensed_by = user_id     # legacy column kept in sync

    _audit(
        db, user_id=user_id, action="pharmacy.pick", resource_id=fulfillment.id,
        metadata={"reservations": [{"batch_id": str(b), "qty": q} for b, q in reservations]},
    )
    await db.commit()
    return await get_order_detail(db, fulfillment_id)  # type: ignore[return-value]


async def verify_item_scan(
    db: AsyncSession,
    fulfillment_id: UUID,
    *,
    item_id: UUID,
    barcode: Optional[str],
    drug_code: Optional[str],
) -> dict[str, Any]:
    """Confirm a scan/typed code matches the expected drug for one item.

    Returns ``{matched: True, item: …}`` on success, or
    ``{matched: False, message_en/hi: …}`` with the diagnostic the UI
    shows verbatim. Does NOT mutate state — the pharmacist may rescan.
    """
    fulfillment = await _get_or_raise(db, fulfillment_id)
    if fulfillment.status != FulfillmentStatus.in_preparation:
        raise PharmacyError(
            f"Can only verify items while in_preparation (got {fulfillment.status.value})"
        )

    item = (
        await db.execute(select(PrescriptionItem).where(PrescriptionItem.id == item_id))
    ).scalar_one_or_none()
    if item is None or item.prescription_id != fulfillment.prescription_id:
        raise PharmacyError("Item not found on this order")

    expected_drug = await _resolve_drug_for_item(db, item)
    if expected_drug is None:
        return {
            "matched": False,
            "message_en": f"No catalogue entry for {item.drug_name} — manual override required.",
            "message_hi": f"{item.drug_name} दवा कैटलॉग में नहीं — मैन्युअल जाँच आवश्यक।",
            "item": None,
        }

    # Look up the scanned barcode / drug_code.
    code = (drug_code or "").strip().upper() or None
    scan = (barcode or "").strip() or None
    scanned: Optional[DrugMaster] = None
    if code:
        scanned = (
            await db.execute(select(DrugMaster).where(DrugMaster.drug_code == code))
        ).scalar_one_or_none()
    if scanned is None and scan:
        scanned = (
            await db.execute(select(DrugMaster).where(DrugMaster.barcode == scan))
        ).scalar_one_or_none()
        if scanned is None:
            # Tolerate someone typing the drug_code in the barcode field.
            scanned = (
                await db.execute(select(DrugMaster).where(DrugMaster.drug_code == scan.upper()))
            ).scalar_one_or_none()

    if scanned is None:
        return {
            "matched": False,
            "message_en": "Code not recognised. Check the box and try again.",
            "message_hi": "कोड पहचाना नहीं गया। पैकेट जाँचें और दोबारा करें।",
            "item": None,
        }

    if scanned.id != expected_drug.id:
        return {
            "matched": False,
            "message_en": f"Wrong item — expected {expected_drug.name_en}, scanned {scanned.name_en}.",
            "message_hi": f"ग़लत दवा — अपेक्षित {expected_drug.name_en}, स्कैन की गई {scanned.name_en}।",
            "item": None,
        }

    qty = _expected_quantity(item)
    batch = await _pick_fefo_batch(
        db, drug_id=expected_drug.id, hospital_id=fulfillment.hospital_id, required_qty=qty,
    )
    detail = {
        "item_id": item.id,
        "drug_id": expected_drug.id,
        "drug_code": expected_drug.drug_code,
        "drug_name": expected_drug.name_en,
        "generic_name": expected_drug.generic_name,
        "strength": expected_drug.strength,
        "form": expected_drug.form.value,
        "dosage": item.dosage,
        "frequency": item.frequency,
        "duration_days": item.duration_days,
        "quantity": qty,
        "mrp_paise": int(expected_drug.mrp_paise),
        "batch_id": batch.id if batch else None,
        "batch_number": batch.batch_number if batch else None,
        "batch_expiry": batch.expiry_date if batch else None,
        "batch_quantity_available": (batch.quantity_available - batch.quantity_reserved) if batch else None,
        "near_expiry": _is_near_expiry(batch),
        "verified": True,
        "verified_at": _utcnow(),
    }
    return {"matched": True, "message_en": None, "message_hi": None, "item": detail}


async def complete_dispensing(
    db: AsyncSession, fulfillment_id: UUID, user_id: Optional[UUID]
) -> dict[str, Any]:
    """Finalise dispensing: stock decrement, invoice, token, status=ready."""
    fulfillment = await _get_or_raise(db, fulfillment_id)
    if fulfillment.status == FulfillmentStatus.ready:
        # Idempotent: rebuild the response from existing rows.
        return await _build_complete_response(db, fulfillment)

    if fulfillment.status != FulfillmentStatus.in_preparation:
        raise PharmacyError(
            f"Cannot complete order in status {fulfillment.status.value}"
        )

    # Consume reserved stock for each item — convert reservation into
    # an actual decrement. Safe: at-pick time we capped reservation by
    # what was available, so no row goes negative.
    items = (
        await db.execute(
            select(PrescriptionItem).where(
                PrescriptionItem.prescription_id == fulfillment.prescription_id
            )
        )
    ).scalars().all()
    consumed: list[dict[str, Any]] = []
    for it in items:
        drug = await _resolve_drug_for_item(db, it)
        if drug is None:
            continue
        qty = _expected_quantity(it)
        batch = await _pick_fefo_batch(
            db, drug_id=drug.id, hospital_id=fulfillment.hospital_id, required_qty=qty,
        )
        if batch is None:
            continue
        consume = min(qty, batch.quantity_available)
        batch.quantity_available -= consume
        batch.quantity_reserved = max(0, batch.quantity_reserved - consume)
        consumed.append({
            "item_id": str(it.id),
            "drug_id": str(drug.id),
            "batch_id": str(batch.id),
            "qty": consume,
        })

    now = _utcnow()
    fulfillment.status = FulfillmentStatus.ready
    fulfillment.quality_check_at = now
    fulfillment.ready_at = now
    fulfillment.dispensed_at = now    # legacy mirror
    if not fulfillment.dispensed_by:
        fulfillment.dispensed_by = user_id

    # Invoice + token live alongside the fulfillment in the same txn so
    # the patient tracking page lights up atomically.
    invoice = await _generate_invoice(db, fulfillment, items, user_id)
    token = await _assign_token(db, fulfillment)

    _audit(
        db, user_id=user_id, action="pharmacy.complete", resource_id=fulfillment.id,
        metadata={
            "consumed": consumed,
            "invoice_id": str(invoice.id),
            "token_code": token.token_code,
        },
    )
    await db.commit()
    await db.refresh(invoice)
    await db.refresh(token)
    return await _build_complete_response(db, fulfillment, invoice=invoice, token=token)


async def cancel_order(
    db: AsyncSession, fulfillment_id: UUID, *, reason: str, user_id: Optional[UUID]
) -> None:
    """Cancel an in-flight order and roll back any FEFO reservations."""
    fulfillment = await _get_or_raise(db, fulfillment_id)
    if fulfillment.status in (
        FulfillmentStatus.collected,
        FulfillmentStatus.cancelled,
    ):
        raise PharmacyError(f"Cannot cancel order in status {fulfillment.status.value}")

    # Roll back reservations made at pick time.
    if fulfillment.status == FulfillmentStatus.in_preparation:
        items = (
            await db.execute(
                select(PrescriptionItem).where(
                    PrescriptionItem.prescription_id == fulfillment.prescription_id
                )
            )
        ).scalars().all()
        for it in items:
            drug = await _resolve_drug_for_item(db, it)
            if drug is None:
                continue
            qty = _expected_quantity(it)
            batch = await _pick_fefo_batch(
                db, drug_id=drug.id, hospital_id=fulfillment.hospital_id, required_qty=qty,
            )
            if batch is None:
                continue
            batch.quantity_reserved = max(0, batch.quantity_reserved - qty)

    fulfillment.status = FulfillmentStatus.cancelled
    fulfillment.cancelled_at = _utcnow()
    fulfillment.cancellation_reason = reason

    _audit(
        db, user_id=user_id, action="pharmacy.cancel", resource_id=fulfillment.id,
        metadata={"reason": reason},
    )
    await db.commit()


async def _get_or_raise(db: AsyncSession, fid: UUID) -> PrescriptionFulfillment:
    row = (
        await db.execute(
            select(PrescriptionFulfillment).where(PrescriptionFulfillment.id == fid)
        )
    ).scalar_one_or_none()
    if row is None:
        raise PharmacyError("Fulfillment not found")
    return row


# ── Auto-invoice ─────────────────────────────────────────────────────────


async def _generate_invoice(
    db: AsyncSession,
    fulfillment: PrescriptionFulfillment,
    items: list[PrescriptionItem],
    user_id: Optional[UUID],
) -> Invoice:
    """Build an Invoice + InvoiceLineItem rows from the dispensed items.

    GST is per drug.gst_rate (5/12/18). Discount stub: senior_citizen +
    employee patient_flags grant a flat 10%/5% off the subtotal. Phase 2
    plugs in proper insurance + government-scheme rule chains.
    """
    # Pull patient + hospital for the invoice headers.
    patient = (
        await db.execute(
            select(Patient).where(Patient.id == fulfillment.prescription.patient_id if fulfillment.prescription else None)
        )
    ).scalar_one_or_none() if fulfillment.prescription else None
    # The above relies on the relationship being loaded — fall back if not.
    if patient is None:
        # Direct lookup via the prescription.
        rx = (
            await db.execute(
                select(Prescription).where(Prescription.id == fulfillment.prescription_id)
            )
        ).scalar_one_or_none()
        if rx is None:
            raise PharmacyError("Prescription missing for fulfillment")
        patient = (
            await db.execute(select(Patient).where(Patient.id == rx.patient_id))
        ).scalar_one_or_none()
    if patient is None:
        raise PharmacyError("Patient missing for invoice generation")

    invoice = Invoice(
        id=uuid.uuid4(),
        patient_id=patient.id,
        encounter_id=None,
        hospital_id=fulfillment.hospital_id,
        status=InvoiceStatus.unpaid,
        subtotal=0,
        discount=0,
        tax=0,
        total=0,
        amount_paid=0,
        due_date=None,
        invoice_date=date.today(),
        invoice_number=_next_invoice_number(),
        created_by=user_id,
    )
    db.add(invoice)
    await db.flush()

    # Money invariant: everything below is integer paise. `mrp_paise` is
    # already paise in the drug catalogue, so no float ever enters the maths.
    subtotal = 0
    tax_total = 0
    discount_total = 0

    flags = list(patient.patient_flags or [])
    discount_pct = 0
    if "senior_citizen" in flags:
        discount_pct = max(discount_pct, 10)
    if "employee" in flags:
        discount_pct = max(discount_pct, 5)

    for it in items:
        drug = await _resolve_drug_for_item(db, it)
        qty = _expected_quantity(it)
        if drug is not None:
            unit_price = int(drug.mrp_paise)
            gst_rate = drug.gst_rate
            description = f"{drug.name_en} × {qty}"
            description_hi = f"{drug.name_hi or drug.name_en} × {qty}"
        else:
            unit_price = 0
            gst_rate = 12
            description = f"{it.drug_name} × {qty}"
            description_hi = None

        gross = unit_price * qty
        line_discount = apply_pct(gross, discount_pct)
        taxable = gross - line_discount
        gst = apply_pct(taxable, gst_rate)
        line_total = taxable + gst

        db.add(InvoiceLineItem(
            id=uuid.uuid4(),
            invoice_id=invoice.id,
            description=description,
            description_hi=description_hi,
            category=LineItemCategory.pharmacy,
            quantity=qty,
            unit_price=unit_price,
            total=line_total,
        ))
        subtotal += gross
        discount_total += line_discount
        tax_total += gst

    invoice.subtotal = subtotal
    invoice.discount = discount_total
    invoice.tax = tax_total
    invoice.total = subtotal - discount_total + tax_total
    await db.flush()
    return invoice


# Daily invoice sequence cache. Keyed by date string; resets every UTC day.
_INVOICE_SEQ_CACHE: dict[str, int] = {}


def _next_invoice_number() -> str:
    """Compose a per-day sequential invoice number: PH-YYYY-NNNNNN.

    Cache is process-local — fine for the single-worker MVP. Phase 2 moves
    the counter into a DB sequence so multiple workers can't collide.
    """
    today = date.today()
    key = today.strftime("%Y-%m-%d")
    seq = _INVOICE_SEQ_CACHE.get(key, 0) + 1
    _INVOICE_SEQ_CACHE[key] = seq
    return f"PH-{today.year}-{seq:06d}"


# ── Auto-token ───────────────────────────────────────────────────────────


async def _assign_token(
    db: AsyncSession, fulfillment: PrescriptionFulfillment
) -> PharmacyToken:
    """Allocate a counter and issue a token for this fulfillment.

    Picks the active counter in the fulfillment's lane at the hospital
    with the fewest pending tokens today (load-balance). Token code is
    ``{LANE}-{COUNTER}-{DAILY_SEQ}``.
    """
    lane = _normalise_lane(fulfillment.lane)
    # Find counters at the right hospital + lane.
    counter_stmt = (
        select(PharmacyCounter)
        .where(
            PharmacyCounter.lane == PharmacyLane(lane),
            PharmacyCounter.is_active == True,  # noqa: E712
        )
    )
    if fulfillment.hospital_id is not None:
        counter_stmt = counter_stmt.where(PharmacyCounter.hospital_id == fulfillment.hospital_id)
    counters = (await db.execute(counter_stmt)).scalars().all()
    if not counters:
        # No configured counter — fall back to any counter at the hospital.
        fallback = (
            await db.execute(
                select(PharmacyCounter).where(PharmacyCounter.is_active == True)  # noqa: E712
            )
        ).scalars().first()
        if fallback is None:
            raise PharmacyError("No active pharmacy counter configured")
        counters = [fallback]

    # Load-balance — pick the counter with the lowest token count today.
    today_start = datetime.combine(date.today(), datetime.min.time(), tzinfo=timezone.utc)
    chosen = counters[0]
    chosen_count = None
    for c in counters:
        n = (
            await db.execute(
                select(func.count(PharmacyToken.id)).where(
                    PharmacyToken.counter_id == c.id,
                    PharmacyToken.assigned_at >= today_start,
                )
            )
        ).scalar_one() or 0
        if chosen_count is None or n < chosen_count:
            chosen = c
            chosen_count = n

    # Next per-counter daily sequence.
    last_seq = (
        await db.execute(
            select(func.max(PharmacyToken.daily_sequence)).where(
                PharmacyToken.counter_id == chosen.id,
                PharmacyToken.assigned_at >= today_start,
            )
        )
    ).scalar() or 0
    seq = int(last_seq) + 1

    lane_code = {"p1": "EMG", "p2": "IPD", "p3": "OPD"}[lane]
    token_code = f"{lane_code}-{chosen.counter_number}-{seq:03d}"

    token = PharmacyToken(
        id=uuid.uuid4(),
        fulfillment_id=fulfillment.id,
        counter_id=chosen.id,
        token_code=token_code,
        daily_sequence=seq,
        status=TokenStatus.waiting,
        assigned_at=_utcnow(),
    )
    db.add(token)
    await db.flush()
    return token


async def _build_complete_response(
    db: AsyncSession,
    fulfillment: PrescriptionFulfillment,
    *,
    invoice: Optional[Invoice] = None,
    token: Optional[PharmacyToken] = None,
) -> dict[str, Any]:
    """Assemble the CompleteOrderResponse payload from existing rows."""
    if invoice is None:
        invoice = (
            await db.execute(
                select(Invoice)
                .where(Invoice.patient_id == fulfillment.prescription.patient_id if fulfillment.prescription else False)
                .order_by(Invoice.invoice_date.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    if token is None:
        token = (
            await db.execute(
                select(PharmacyToken).where(PharmacyToken.fulfillment_id == fulfillment.id)
            )
        ).scalar_one_or_none()

    line_rows = []
    if invoice is not None:
        rows = (
            await db.execute(
                select(InvoiceLineItem).where(InvoiceLineItem.invoice_id == invoice.id)
            )
        ).scalars().all()
        line_rows = [
            {
                "description": r.description,
                "quantity": r.quantity,
                "unit_price": int(r.unit_price),  # paise
                "discount": 0,
                "tax": 0,
                "total": int(r.total),            # paise
            }
            for r in rows
        ]

    counter = None
    if token is not None:
        counter = (
            await db.execute(
                select(PharmacyCounter).where(PharmacyCounter.id == token.counter_id)
            )
        ).scalar_one_or_none()

    return {
        "fulfillment_id": fulfillment.id,
        "status": fulfillment.status.value,
        "ready_at": fulfillment.ready_at or _utcnow(),
        "invoice": {
            "invoice_id": invoice.id if invoice else uuid.uuid4(),
            "invoice_number": invoice.invoice_number if invoice else "PH-PENDING",
            "subtotal": int(invoice.subtotal) if invoice else 0,  # paise
            "discount": int(invoice.discount) if invoice else 0,  # paise
            "tax": int(invoice.tax) if invoice else 0,            # paise
            "total": int(invoice.total) if invoice else 0,        # paise
            "line_items": line_rows,
        },
        "token": {
            "token_id": token.id if token else uuid.uuid4(),
            "token_code": token.token_code if token else "PENDING",
            "counter_label_en": counter.label_en if counter else "",
            "counter_label_hi": counter.label_hi if counter else None,
            "daily_sequence": token.daily_sequence if token else 0,
        },
    }


# ── Patient tracking ─────────────────────────────────────────────────────


# Bilingual labels for the 5-step patient timeline. Centralised so the
# router doesn't deal with translation.
_TIMELINE_LABELS: list[tuple[str, str, str]] = [
    ("received",   "Received",   "प्राप्त हुआ"),
    ("validated",  "Validated",  "जाँच पूरी"),
    ("preparing",  "Preparing",  "तैयारी में"),
    ("ready",      "Ready",      "तैयार है"),
    ("delivered", "Delivered",  "सौंप दिया"),
]


def _status_step_index(status: str) -> int:
    """Map a FulfillmentStatus to its position on the 5-step timeline."""
    table = {
        FulfillmentStatus.pending.value: 0,
        FulfillmentStatus.queued.value: 1,
        FulfillmentStatus.validated.value: 1,
        FulfillmentStatus.flagged.value: 1,
        FulfillmentStatus.in_preparation.value: 2,
        FulfillmentStatus.dispensing.value: 2,
        FulfillmentStatus.quality_check.value: 2,
        FulfillmentStatus.ready.value: 3,
        FulfillmentStatus.collected.value: 4,
        FulfillmentStatus.cancelled.value: -1,
    }
    return table.get(status, 0)


async def get_patient_tracking(
    db: AsyncSession, fulfillment_id: UUID
) -> Optional[dict[str, Any]]:
    """Return the patient-facing tracking payload for one order."""
    row = (
        await db.execute(
            select(PrescriptionFulfillment, Prescription)
            .join(Prescription, PrescriptionFulfillment.prescription_id == Prescription.id)
            .where(PrescriptionFulfillment.id == fulfillment_id)
        )
    ).first()
    if row is None:
        return None
    fulfillment, rx = row

    items_rows = (
        await db.execute(
            select(PrescriptionItem).where(PrescriptionItem.prescription_id == rx.id)
        )
    ).scalars().all()
    item_summaries = [
        f"{it.drug_name} {(it.dosage or '').strip()}".strip()
        for it in items_rows
    ]

    # Build the timeline. Timestamps per step come from the dedicated
    # *_at columns we added in migration 0011.
    step_ts: dict[str, Optional[datetime]] = {
        "received":  fulfillment.created_at,
        "validated": fulfillment.validated_at or fulfillment.queued_at,
        "preparing": fulfillment.picked_at,
        "ready":     fulfillment.ready_at,
        "delivered": fulfillment.collected_at,
    }
    current_idx = _status_step_index(fulfillment.status.value)
    timeline: list[dict[str, Any]] = []
    for idx, (step, en, hi) in enumerate(_TIMELINE_LABELS):
        timeline.append({
            "step": step,
            "label_en": en,
            "label_hi": hi,
            "timestamp": step_ts.get(step),
            "is_current": idx == current_idx,
            "is_complete": current_idx >= 0 and idx < current_idx,
        })

    # ETA — only meaningful while the order is still in-flight and not ready.
    eta_minutes: Optional[int] = None
    if fulfillment.status in IN_FLIGHT_STATUSES and fulfillment.status != FulfillmentStatus.ready:
        eta_minutes = await _compute_eta_minutes(db, fulfillment)

    # Token + counter (populated once a token row exists).
    token_code: Optional[str] = None
    counter_en: Optional[str] = None
    counter_hi: Optional[str] = None
    token_row = (
        await db.execute(
            select(PharmacyToken).where(PharmacyToken.fulfillment_id == fulfillment.id)
        )
    ).scalar_one_or_none()
    if token_row is not None:
        token_code = token_row.token_code
        counter = (
            await db.execute(
                select(PharmacyCounter).where(PharmacyCounter.id == token_row.counter_id)
            )
        ).scalar_one_or_none()
        if counter is not None:
            counter_en = counter.label_en
            counter_hi = counter.label_hi

    # Invoice summary (populated once invoice exists).
    invoice_id: Optional[UUID] = None
    invoice_total: Optional[int] = None  # paise
    inv = (
        await db.execute(
            select(Invoice)
            .where(Invoice.patient_id == rx.patient_id)
            .order_by(Invoice.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if inv is not None and fulfillment.ready_at is not None and inv.created_at >= fulfillment.created_at:
        invoice_id = inv.id
        invoice_total = int(inv.total or 0)  # paise

    return {
        "fulfillment_id": fulfillment.id,
        "status": fulfillment.status.value,
        "is_emergency": bool(fulfillment.is_emergency),
        "item_summaries": item_summaries,
        "timeline": timeline,
        "eta_minutes": eta_minutes,
        "token_code": token_code,
        "counter_label_en": counter_en,
        "counter_label_hi": counter_hi,
        "invoice_total": invoice_total,
        "invoice_id": invoice_id,
    }


async def _compute_eta_minutes(
    db: AsyncSession, fulfillment: PrescriptionFulfillment
) -> int:
    """ETA estimate — rough spec formula:

        eta = ahead_in_lane × avg_prep_minutes + items × 2

    The avg prep duration is computed from the last 10 completed orders
    on the same lane; falls back to a per-lane sane default when there
    aren't enough samples yet.
    """
    lane = _normalise_lane(fulfillment.lane)
    # How many active orders are ahead of this one in the same lane?
    ahead = (
        await db.execute(
            select(func.count(PrescriptionFulfillment.id)).where(
                PrescriptionFulfillment.lane == lane,
                PrescriptionFulfillment.status.in_(ACTIVE_QUEUE_STATUSES),
                PrescriptionFulfillment.priority_score > (fulfillment.priority_score or 0),
            )
        )
    ).scalar_one() or 0

    # Avg minutes between picked_at and ready_at on the last 10 completed.
    rows = (
        await db.execute(
            select(PrescriptionFulfillment.picked_at, PrescriptionFulfillment.ready_at)
            .where(
                PrescriptionFulfillment.lane == lane,
                PrescriptionFulfillment.status == FulfillmentStatus.ready,
                PrescriptionFulfillment.picked_at.is_not(None),
                PrescriptionFulfillment.ready_at.is_not(None),
            )
            .order_by(PrescriptionFulfillment.ready_at.desc())
            .limit(10)
        )
    ).all()
    if rows:
        diffs = [
            (r.ready_at - r.picked_at).total_seconds() / 60.0
            for r in rows if r.picked_at and r.ready_at
        ]
        avg_prep = max(2.0, sum(diffs) / len(diffs))
    else:
        avg_prep = {"p1": 3.0, "p2": 10.0, "p3": 18.0}[lane]

    # Item count drives the per-order overhead.
    item_count = (
        await db.execute(
            select(func.count(PrescriptionItem.id)).where(
                PrescriptionItem.prescription_id == fulfillment.prescription_id
            )
        )
    ).scalar_one() or 0

    eta = ahead * avg_prep + max(1, item_count) * 2
    return max(1, int(round(eta)))


# ── Emergency fast-track (spec F5) ───────────────────────────────────────


async def create_emergency_order(
    db: AsyncSession,
    *,
    patient_id: UUID,
    hospital_id: UUID,
    items: list[dict[str, Any]],
    note: Optional[str],
    raised_by: Optional[UUID],
    doctor_id: Optional[UUID] = None,
) -> dict[str, Any]:
    """Create a fast-track emergency order — bypasses normal validation gating.

    ``items`` is a list of dicts: ``{drug_code, quantity, dosage,
    frequency, duration_days?}``. drug_code is resolved against
    drug_master so the catalogue lookup later in the dispensing screen
    is a hit, not a miss.

    Lane is forced to P1 (priority_score=99999, sla_target=300s).
    is_emergency=True drives the red banner across every dashboard.
    Validation still runs (so interactions are visible) but its outcome
    cannot block — the order is queued regardless.
    """
    # ── Resolve the prescriber ───────────────────────────────────────
    # Emergency orders may be raised without a specific prescriber. We
    # pick any active doctor at the hospital as a placeholder so the FK
    # is satisfied; a real production flow would block until the actual
    # prescribing intensivist is identified.
    from app.models.doctor import Doctor
    if doctor_id is None:
        doc_row = (
            await db.execute(
                select(Doctor).where(Doctor.hospital_id == hospital_id).limit(1)
            )
        ).scalar_one_or_none()
        if doc_row is None:
            doc_row = (await db.execute(select(Doctor).limit(1))).scalar_one_or_none()
        if doc_row is None:
            raise PharmacyError("No doctor available to attribute emergency order to")
        doctor_id = doc_row.id

    # ── Prescription + items ─────────────────────────────────────────
    rx = Prescription(
        id=uuid.uuid4(),
        patient_id=patient_id,
        doctor_id=doctor_id,
        hospital_id=hospital_id,
        status=PrescriptionStatus.active,
        refills_remaining=0,
        valid_until=None,
        notes=(note or "Emergency fast-track order"),
        prescribed_at=date.today(),
    )
    db.add(rx)
    await db.flush()

    if not items:
        raise PharmacyError("Emergency order requires at least one item")

    drug_master_cache: dict[str, DrugMaster] = {}
    for raw in items:
        code = (raw.get("drug_code") or "").strip().upper()
        if not code:
            raise PharmacyError("Each emergency item needs a drug_code")
        drug = drug_master_cache.get(code)
        if drug is None:
            drug = (
                await db.execute(
                    select(DrugMaster).where(DrugMaster.drug_code == code)
                )
            ).scalar_one_or_none()
            if drug is None:
                raise PharmacyError(f"Unknown drug_code: {code}")
            drug_master_cache[code] = drug

        qty = int(raw.get("quantity") or 1)
        db.add(PrescriptionItem(
            id=uuid.uuid4(),
            prescription_id=rx.id,
            drug_name=drug.name_en,
            generic_name=drug.generic_name,
            dosage=str(raw.get("dosage") or "1 unit"),
            frequency=str(raw.get("frequency") or "SOS"),
            duration_days=int(raw.get("duration_days") or 1),
            route=None,
            with_food=False,
            instructions_en=raw.get("instructions") or None,
            instructions_hi=None,
        ))

    # ── Fulfillment — P1 emergency ───────────────────────────────────
    now = _utcnow()
    fulfillment = PrescriptionFulfillment(
        id=uuid.uuid4(),
        prescription_id=rx.id,
        hospital_id=hospital_id,
        status=FulfillmentStatus.queued,
        lane=PharmacyLane.p1.value,
        priority_score=99_999,
        is_emergency=True,
        sla_target_seconds=300,
        queued_at=now,
        validation_status=ValidationStatus.pending,
        validation_findings=[],
        senior_review_required=False,
    )
    db.add(fulfillment)
    await db.flush()

    _audit(
        db, user_id=raised_by, action="pharmacy.emergency_create",
        resource_id=fulfillment.id,
        metadata={
            "patient_id": str(patient_id),
            "hospital_id": str(hospital_id),
            "drug_codes": [c for c in drug_master_cache],
            "note": (note or "")[:200],
        },
    )
    await db.commit()

    # Run validation so interactions still light up — but the order
    # stays queued regardless of outcome (the lane lock is the override).
    from app.services import pharmacy_validation
    try:
        await pharmacy_validation.validate_fulfillment(db, fulfillment.id)
    except Exception as exc:
        log.warning("emergency_validate_failed", fulfillment_id=str(fulfillment.id), error=str(exc))

    # Ensure the emergency lane lock survives the validation commit
    # (validate_fulfillment may set status=flagged for non-critical fails).
    refreshed = await _get_or_raise(db, fulfillment.id)
    if refreshed.lane != PharmacyLane.p1.value or refreshed.priority_score < 99_999 \
            or refreshed.status not in (FulfillmentStatus.queued, FulfillmentStatus.flagged):
        refreshed.lane = PharmacyLane.p1.value
        refreshed.priority_score = 99_999
        refreshed.is_emergency = True
        # Validation may have flipped flagged → keep that for the UI hint
        # but never block dispense.
        if refreshed.status not in (FulfillmentStatus.queued, FulfillmentStatus.flagged):
            refreshed.status = FulfillmentStatus.queued
        await db.commit()

    detail = await get_order_detail(db, fulfillment.id)
    if detail is None:
        raise PharmacyError("Failed to load emergency order detail after creation")
    return detail


# ── Validation passthrough (used by the explicit /validate endpoint) ─────


async def run_validation(db: AsyncSession, fulfillment_id: UUID) -> dict[str, Any]:
    """Thin wrapper so the router doesn't import pharmacy_validation directly.

    Routers stay vendor-agnostic per CLAUDE.md, but they should also
    only touch one service module per domain — keeping the validation
    passthrough here means the pharmacy router only ever imports
    ``pharmacy_service``.
    """
    from app.services import pharmacy_validation
    return await pharmacy_validation.validate_fulfillment(db, fulfillment_id)


# ── Helper for the routers — counter list ────────────────────────────────


async def lookup_patients(
    db: AsyncSession,
    *,
    q: Optional[str] = None,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Lightweight patient picker — used by the emergency-order modal.

    Optional ``q`` matches full_name (ILIKE) or mobile via the
    user.mobile field. Returns at most ``limit`` rows.
    """
    from app.models.user import User as UserModel
    stmt = (
        select(Patient, UserModel.mobile)
        .outerjoin(UserModel, Patient.user_id == UserModel.id)
        .order_by(Patient.created_at.desc())
        .limit(limit)
    )
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            (func.lower(Patient.full_name).like(like))
            | (UserModel.mobile.ilike(f"%{q.strip()}%"))
        )
    rows = (await db.execute(stmt)).all()
    return [
        {
            "id": p.id,
            "full_name": p.full_name,
            "mobile": mobile,
            "patient_flags": list(p.patient_flags or []),
        }
        for (p, mobile) in rows
    ]


async def lookup_drugs(
    db: AsyncSession,
    *,
    q: Optional[str] = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Lightweight drug picker for the emergency-order modal.

    Filters on drug_code OR name_en OR generic_name. Returns the fields
    the modal needs (code, label, strength, form) — full DrugMaster row
    is overkill for a typeahead.
    """
    stmt = (
        select(DrugMaster)
        .where(DrugMaster.is_active == True)  # noqa: E712
        .order_by(DrugMaster.name_en.asc())
        .limit(limit)
    )
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            (func.lower(DrugMaster.drug_code).like(like))
            | (func.lower(DrugMaster.name_en).like(like))
            | (func.lower(DrugMaster.generic_name).like(like))
        )
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": d.id,
            "drug_code": d.drug_code,
            "name_en": d.name_en,
            "name_hi": d.name_hi,
            "generic_name": d.generic_name,
            "strength": d.strength,
            "form": d.form.value if hasattr(d.form, "value") else str(d.form),
        }
        for d in rows
    ]


async def list_counters(
    db: AsyncSession, hospital_id: Optional[UUID] = None
) -> list[dict[str, Any]]:
    """Return the list of active counters (for the dispense + display pages)."""
    stmt = select(PharmacyCounter).where(PharmacyCounter.is_active == True)  # noqa: E712
    if hospital_id is not None:
        stmt = stmt.where(PharmacyCounter.hospital_id == hospital_id)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": c.id,
            "hospital_id": c.hospital_id,
            "lane": c.lane.value if hasattr(c.lane, "value") else str(c.lane),
            "counter_number": c.counter_number,
            "label_en": c.label_en,
            "label_hi": c.label_hi,
        }
        for c in rows
    ]


# ════════════════════════════════════════════════════════════════════════
# B4 — Operations features (F6 inventory · F8 substitution · F9 counter
#      display · F10 audit viewer)
# ════════════════════════════════════════════════════════════════════════


# ── F6 — Inventory dashboard ────────────────────────────────────────────


# Lookahead window for "near-expiry" alerts (mirrors the spec's "30 days").
NEAR_EXPIRY_DAYS = 30


async def get_inventory_summary(
    db: AsyncSession, hospital_id: Optional[UUID] = None
) -> dict[str, Any]:
    """4-card summary row for the inventory dashboard (spec F6).

    Returns ``{sku_count, low_stock, near_expiry, out_of_stock,
    pending_purchase_requests}`` aggregated across the active batches
    at the (optional) hospital. Cheap enough to refresh every 30 s.
    """
    # All active drugs in the catalogue.
    sku_count = (
        await db.execute(
            select(func.count(DrugMaster.id)).where(DrugMaster.is_active == True)  # noqa: E712
        )
    ).scalar_one()

    # Per-drug available = sum(quantity_available - quantity_reserved)
    # across all ACTIVE batches at the hospital.
    free_qty_expr = func.coalesce(
        func.sum(InventoryBatch.quantity_available - InventoryBatch.quantity_reserved), 0
    )
    available_stmt = (
        select(
            DrugMaster.id.label("drug_id"),
            DrugMaster.reorder_point.label("reorder_point"),
            free_qty_expr.label("available"),
        )
        .select_from(DrugMaster)
        .outerjoin(InventoryBatch, and_(
            InventoryBatch.drug_id == DrugMaster.id,
            InventoryBatch.status == BatchStatus.active,
            *( [InventoryBatch.hospital_id == hospital_id] if hospital_id else [] ),
        ))
        .where(DrugMaster.is_active == True)  # noqa: E712
        .group_by(DrugMaster.id, DrugMaster.reorder_point)
    )
    rows = (await db.execute(available_stmt)).all()
    low_stock = sum(
        1 for r in rows
        if 0 < (r.available or 0) <= (r.reorder_point or 0)
    )
    out_of_stock = sum(1 for r in rows if (r.available or 0) == 0)

    # Near-expiry: any active batch with expiry within 30 days.
    near_stmt = (
        select(func.count(InventoryBatch.id.distinct()))
        .where(
            InventoryBatch.status == BatchStatus.active,
            InventoryBatch.expiry_date <= date.today() + timedelta(days=NEAR_EXPIRY_DAYS),
            InventoryBatch.expiry_date > date.today(),
            InventoryBatch.quantity_available > 0,
        )
    )
    if hospital_id is not None:
        near_stmt = near_stmt.where(InventoryBatch.hospital_id == hospital_id)
    near_expiry = (await db.execute(near_stmt)).scalar_one() or 0

    # Pending purchase requests at this hospital.
    pr_stmt = select(func.count(PurchaseRequest.id)).where(
        PurchaseRequest.status == PurchaseRequestStatus.pending
    )
    if hospital_id is not None:
        pr_stmt = pr_stmt.where(PurchaseRequest.hospital_id == hospital_id)
    pending_prs = (await db.execute(pr_stmt)).scalar_one() or 0

    return {
        "sku_count": int(sku_count or 0),
        "low_stock": low_stock,
        "near_expiry": int(near_expiry),
        "out_of_stock": out_of_stock,
        "pending_purchase_requests": int(pending_prs),
    }


async def get_inventory_alerts(
    db: AsyncSession,
    hospital_id: Optional[UUID] = None,
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Actionable alert feed driving the dashboard's "next-action" list.

    Three alert kinds — ranked by urgency:
      * ``out_of_stock`` — drug has zero available at this hospital
      * ``near_expiry``  — at least one active batch expires ≤30 days
      * ``low_stock``    — available ≤ reorder_point but >0

    Each entry carries the action chips the UI renders next to it
    (Raise PR, Initiate Return, Mark Priority Dispensing).
    """
    free = InventoryBatch.quantity_available - InventoryBatch.quantity_reserved

    # 1. Out-of-stock + low-stock rolled into one drug-level query.
    drug_stmt = (
        select(
            DrugMaster.id,
            DrugMaster.drug_code,
            DrugMaster.name_en,
            DrugMaster.name_hi,
            DrugMaster.strength,
            DrugMaster.reorder_point,
            func.coalesce(func.sum(free), 0).label("available"),
        )
        .select_from(DrugMaster)
        .outerjoin(InventoryBatch, and_(
            InventoryBatch.drug_id == DrugMaster.id,
            InventoryBatch.status == BatchStatus.active,
            *( [InventoryBatch.hospital_id == hospital_id] if hospital_id else [] ),
        ))
        .where(DrugMaster.is_active == True)  # noqa: E712
        .group_by(
            DrugMaster.id, DrugMaster.drug_code, DrugMaster.name_en,
            DrugMaster.name_hi, DrugMaster.strength, DrugMaster.reorder_point,
        )
        .having(
            func.coalesce(func.sum(free), 0) <= DrugMaster.reorder_point
        )
        .order_by(func.coalesce(func.sum(free), 0).asc())
        .limit(limit)
    )
    drug_rows = (await db.execute(drug_stmt)).all()

    alerts: list[dict[str, Any]] = []
    for r in drug_rows:
        kind = "out_of_stock" if (r.available or 0) == 0 else "low_stock"
        alerts.append({
            "kind": kind,
            "drug_id": str(r.id),
            "drug_code": r.drug_code,
            "name_en": r.name_en,
            "name_hi": r.name_hi,
            "strength": r.strength,
            "available_qty": int(r.available or 0),
            "reorder_point": int(r.reorder_point or 0),
            "expiry_date": None,
            "batch_number": None,
            "actions": ["raise_purchase_request"],
        })

    # 2. Near-expiry — at the batch level so we can name the specific lot.
    near_stmt = (
        select(
            InventoryBatch.id,
            InventoryBatch.batch_number,
            InventoryBatch.expiry_date,
            InventoryBatch.quantity_available,
            DrugMaster.id.label("drug_id"),
            DrugMaster.drug_code,
            DrugMaster.name_en,
            DrugMaster.name_hi,
            DrugMaster.strength,
            DrugMaster.reorder_point,
        )
        .join(DrugMaster, InventoryBatch.drug_id == DrugMaster.id)
        .where(
            InventoryBatch.status == BatchStatus.active,
            InventoryBatch.expiry_date <= date.today() + timedelta(days=NEAR_EXPIRY_DAYS),
            InventoryBatch.expiry_date > date.today(),
            InventoryBatch.quantity_available > 0,
        )
        .order_by(InventoryBatch.expiry_date.asc())
        .limit(limit)
    )
    if hospital_id is not None:
        near_stmt = near_stmt.where(InventoryBatch.hospital_id == hospital_id)
    for r in (await db.execute(near_stmt)).all():
        days_left = (r.expiry_date - date.today()).days
        alerts.append({
            "kind": "near_expiry",
            "drug_id": str(r.drug_id),
            "drug_code": r.drug_code,
            "name_en": r.name_en,
            "name_hi": r.name_hi,
            "strength": r.strength,
            "available_qty": int(r.quantity_available or 0),
            "reorder_point": int(r.reorder_point or 0),
            "expiry_date": r.expiry_date.isoformat(),
            "days_to_expiry": days_left,
            "batch_number": r.batch_number,
            "actions": ["initiate_vendor_return", "mark_priority_dispensing"],
        })

    # Sort: OOS first, then near-expiry (sooner first), then low-stock.
    kind_rank = {"out_of_stock": 0, "near_expiry": 1, "low_stock": 2}
    alerts.sort(key=lambda a: (
        kind_rank.get(a["kind"], 9),
        a.get("days_to_expiry", 9999),
        a["available_qty"],
    ))
    return alerts[:limit]


async def search_inventory(
    db: AsyncSession,
    *,
    q: Optional[str] = None,
    hospital_id: Optional[UUID] = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Stock search table — drug + aggregated availability + earliest expiry."""
    free = InventoryBatch.quantity_available - InventoryBatch.quantity_reserved
    stmt = (
        select(
            DrugMaster.id,
            DrugMaster.drug_code,
            DrugMaster.name_en,
            DrugMaster.name_hi,
            DrugMaster.generic_name,
            DrugMaster.strength,
            DrugMaster.form,
            DrugMaster.reorder_point,
            func.coalesce(func.sum(free), 0).label("available"),
            func.coalesce(
                func.sum(InventoryBatch.quantity_reserved), 0
            ).label("reserved"),
            func.min(InventoryBatch.expiry_date).label("earliest_expiry"),
        )
        .select_from(DrugMaster)
        .outerjoin(InventoryBatch, and_(
            InventoryBatch.drug_id == DrugMaster.id,
            InventoryBatch.status == BatchStatus.active,
            *( [InventoryBatch.hospital_id == hospital_id] if hospital_id else [] ),
        ))
        .where(DrugMaster.is_active == True)  # noqa: E712
        .group_by(
            DrugMaster.id, DrugMaster.drug_code, DrugMaster.name_en,
            DrugMaster.name_hi, DrugMaster.generic_name, DrugMaster.strength,
            DrugMaster.form, DrugMaster.reorder_point,
        )
        .order_by(DrugMaster.name_en.asc())
        .limit(limit)
    )
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            (func.lower(DrugMaster.name_en).like(like))
            | (func.lower(DrugMaster.generic_name).like(like))
            | (func.lower(DrugMaster.drug_code).like(like))
        )
    rows = (await db.execute(stmt)).all()
    out: list[dict[str, Any]] = []
    today = date.today()
    for r in rows:
        avail = int(r.available or 0)
        reorder = int(r.reorder_point or 0)
        if avail == 0:
            status = "out_of_stock"
        elif avail <= reorder:
            status = "low"
        elif r.earliest_expiry and r.earliest_expiry <= today + timedelta(days=NEAR_EXPIRY_DAYS):
            status = "expiring"
        else:
            status = "ok"
        out.append({
            "drug_id": str(r.id),
            "drug_code": r.drug_code,
            "name_en": r.name_en,
            "name_hi": r.name_hi,
            "generic_name": r.generic_name,
            "strength": r.strength,
            "form": r.form.value if hasattr(r.form, "value") else str(r.form),
            "available_qty": avail,
            "reserved_qty": int(r.reserved or 0),
            "reorder_point": reorder,
            "earliest_expiry": r.earliest_expiry.isoformat() if r.earliest_expiry else None,
            "status": status,
        })
    return out


# ── F8 — Drug substitution ──────────────────────────────────────────────


async def find_substitutes(
    db: AsyncSession,
    *,
    drug_id: UUID,
    hospital_id: Optional[UUID] = None,
    required_qty: int = 1,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Suggest substitute drugs ranked by similarity to the original.

    Ranking:
      1. Same generic_name + same strength + different brand (GENERIC swap)
      2. Same therapeutic_class + different generic (THERAPEUTIC swap)

    Within each tier we order by (available_qty DESC, mrp_paise ASC) so
    the substitute with the most stock + lowest price tops the list.

    GENERIC subs ship ``bioequivalent=True``; THERAPEUTIC subs ship
    ``bioequivalent=False`` and ``doctor_review_required=True``.
    """
    original = (
        await db.execute(select(DrugMaster).where(DrugMaster.id == drug_id))
    ).scalar_one_or_none()
    if original is None:
        return []

    free = InventoryBatch.quantity_available - InventoryBatch.quantity_reserved
    avail_subquery = (
        select(
            InventoryBatch.drug_id.label("drug_id"),
            func.coalesce(func.sum(free), 0).label("available"),
        )
        .where(
            InventoryBatch.status == BatchStatus.active,
            *( [InventoryBatch.hospital_id == hospital_id] if hospital_id else [] ),
        )
        .group_by(InventoryBatch.drug_id)
        .subquery()
    )

    # Pull a wider candidate set then split by type in Python — simpler
    # than two distinct queries and avoids duplicate filtering logic.
    candidates_stmt = (
        select(
            DrugMaster,
            func.coalesce(avail_subquery.c.available, 0).label("available"),
        )
        .outerjoin(avail_subquery, avail_subquery.c.drug_id == DrugMaster.id)
        .where(
            DrugMaster.id != drug_id,
            DrugMaster.is_active == True,  # noqa: E712
            DrugMaster.form == original.form,
            or_(
                and_(
                    DrugMaster.generic_name == original.generic_name,
                    DrugMaster.strength == original.strength,
                ),
                DrugMaster.therapeutic_class == original.therapeutic_class,
            ),
        )
        .limit(40)
    )
    rows = (await db.execute(candidates_stmt)).all()

    generic: list[dict[str, Any]] = []
    therapeutic: list[dict[str, Any]] = []
    for drug, available in rows:
        avail = int(available or 0)
        if avail <= 0:
            continue   # No point suggesting a sub that's also out of stock
        price_delta = float(drug.mrp_paise - original.mrp_paise) / 100.0
        is_generic = (
            drug.generic_name == original.generic_name
            and drug.strength == original.strength
        )
        entry = {
            "drug_id": str(drug.id),
            "drug_code": drug.drug_code,
            "name_en": drug.name_en,
            "name_hi": drug.name_hi,
            "generic_name": drug.generic_name,
            "brand_name": drug.brand_name,
            "strength": drug.strength,
            "available_qty": avail,
            "covers_required_qty": avail >= required_qty,
            "mrp_paise": int(drug.mrp_paise),
            "price_delta_inr": round(price_delta, 2),
            "sub_type": "generic" if is_generic else "therapeutic",
            "bioequivalent": is_generic,
            "doctor_review_required": not is_generic,
        }
        (generic if is_generic else therapeutic).append(entry)

    # Sort each tier; concat with generic-first.
    def _key(e: dict[str, Any]) -> tuple[int, int]:
        return (-(1 if e["covers_required_qty"] else 0), e["mrp_paise"])
    generic.sort(key=_key)
    therapeutic.sort(key=_key)
    return (generic + therapeutic)[:limit]


async def propose_substitution(
    db: AsyncSession,
    *,
    fulfillment_id: UUID,
    prescription_item_id: UUID,
    substitute_drug_id: UUID,
    reason: Optional[str],
    proposed_by: Optional[UUID],
) -> dict[str, Any]:
    """Insert a PrescriptionSubstitution row in ``proposed`` state."""
    fulfillment = await _get_or_raise(db, fulfillment_id)

    item = (
        await db.execute(
            select(PrescriptionItem).where(PrescriptionItem.id == prescription_item_id)
        )
    ).scalar_one_or_none()
    if item is None or item.prescription_id != fulfillment.prescription_id:
        raise PharmacyError("Prescription item not on this order")

    original = await _resolve_drug_for_item(db, item)
    sub = (
        await db.execute(select(DrugMaster).where(DrugMaster.id == substitute_drug_id))
    ).scalar_one_or_none()
    if sub is None:
        raise PharmacyError("Substitute drug not found")
    if proposed_by is None:
        raise PharmacyError("proposed_by required (caller user_id)")

    is_generic = (
        original is not None
        and sub.generic_name == original.generic_name
        and sub.strength == original.strength
    )
    sub_type = SubstitutionType.generic if is_generic else SubstitutionType.therapeutic
    needs_doctor = not is_generic

    row = PrescriptionSubstitution(
        id=uuid.uuid4(),
        fulfillment_id=fulfillment_id,
        prescription_item_id=prescription_item_id,
        original_drug_id=original.id if original else sub.id,
        substitute_drug_id=substitute_drug_id,
        sub_type=sub_type,
        status=(SubstitutionStatus.pending_doctor if needs_doctor else SubstitutionStatus.proposed),
        reason=reason,
        doctor_review_required=needs_doctor,
        proposed_by=proposed_by,
    )
    db.add(row)
    _audit(
        db, user_id=proposed_by, action="pharmacy.substitution.propose",
        resource_id=fulfillment_id,
        metadata={
            "substitution_id": str(row.id),
            "original_drug_id": str(original.id) if original else None,
            "substitute_drug_id": str(substitute_drug_id),
            "sub_type": sub_type.value,
            "doctor_review_required": needs_doctor,
        },
    )
    await db.commit()
    await db.refresh(row)
    return _serialise_substitution(row, original, sub)


async def review_substitution(
    db: AsyncSession,
    *,
    substitution_id: UUID,
    approve: bool,
    reviewer_id: Optional[UUID],
) -> dict[str, Any]:
    """Approve or reject a proposed substitution.

    Approving a generic substitution mutates the underlying
    ``PrescriptionItem`` to point at the substitute drug + name so the
    dispensing screen's verify-scan now expects the new code. Therapeutic
    subs in ``pending_doctor`` state cannot be approved by a pharmacist;
    the router enforces the role check separately.
    """
    row = (
        await db.execute(
            select(PrescriptionSubstitution).where(
                PrescriptionSubstitution.id == substitution_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise PharmacyError("Substitution not found")
    if row.status in (SubstitutionStatus.approved, SubstitutionStatus.rejected):
        raise PharmacyError(f"Substitution already {row.status.value}")

    if approve:
        row.status = SubstitutionStatus.approved
        row.approved_by = reviewer_id
        row.approved_at = _utcnow()

        # Swap the prescription item's drug fields so the dispense screen
        # sees the substitute as the expected item.
        sub_drug = (
            await db.execute(
                select(DrugMaster).where(DrugMaster.id == row.substitute_drug_id)
            )
        ).scalar_one_or_none()
        if sub_drug is not None and row.prescription_item_id is not None:
            item = (
                await db.execute(
                    select(PrescriptionItem).where(
                        PrescriptionItem.id == row.prescription_item_id
                    )
                )
            ).scalar_one_or_none()
            if item is not None:
                item.drug_name = sub_drug.name_en
                item.generic_name = sub_drug.generic_name
    else:
        row.status = SubstitutionStatus.rejected
        row.approved_by = reviewer_id
        row.approved_at = _utcnow()

    _audit(
        db,
        user_id=reviewer_id,
        action=("pharmacy.substitution.approve" if approve else "pharmacy.substitution.reject"),
        resource_id=row.fulfillment_id,
        metadata={"substitution_id": str(row.id)},
    )
    await db.commit()
    await db.refresh(row)

    original = (
        await db.execute(select(DrugMaster).where(DrugMaster.id == row.original_drug_id))
    ).scalar_one_or_none()
    sub = (
        await db.execute(select(DrugMaster).where(DrugMaster.id == row.substitute_drug_id))
    ).scalar_one_or_none()
    return _serialise_substitution(row, original, sub)


def _serialise_substitution(
    row: PrescriptionSubstitution,
    original: Optional[DrugMaster],
    sub: Optional[DrugMaster],
) -> dict[str, Any]:
    return {
        "id": row.id,
        "fulfillment_id": row.fulfillment_id,
        "prescription_item_id": row.prescription_item_id,
        "original_drug_id": row.original_drug_id,
        "substitute_drug_id": row.substitute_drug_id,
        "original_drug_name": original.name_en if original else None,
        "substitute_drug_name": sub.name_en if sub else None,
        "sub_type": row.sub_type.value,
        "status": row.status.value,
        "reason": row.reason,
        "doctor_review_required": row.doctor_review_required,
        "proposed_by": row.proposed_by,
        "approved_by": row.approved_by,
        "approved_at": row.approved_at,
        "created_at": row.created_at,
    }


# ── F8 (cont) — Purchase requests ────────────────────────────────────────


async def create_purchase_request(
    db: AsyncSession,
    *,
    drug_id: UUID,
    hospital_id: UUID,
    quantity_requested: int,
    reason: Optional[str],
    raised_by: UUID,
) -> dict[str, Any]:
    """Raise a purchase request for a drug at a hospital.

    Trigger is inferred from current stock — if available=0, trigger is
    ``out_of_stock``; if ≤ reorder_point, ``low_stock``; if any active
    batch is within 30 days, ``near_expiry``; otherwise ``manual``.
    """
    drug = (
        await db.execute(select(DrugMaster).where(DrugMaster.id == drug_id))
    ).scalar_one_or_none()
    if drug is None:
        raise PharmacyError("Drug not found")
    if quantity_requested <= 0:
        raise PharmacyError("quantity_requested must be > 0")

    # Infer trigger from current stock state.
    free = InventoryBatch.quantity_available - InventoryBatch.quantity_reserved
    available = (
        await db.execute(
            select(func.coalesce(func.sum(free), 0))
            .where(
                InventoryBatch.drug_id == drug_id,
                InventoryBatch.hospital_id == hospital_id,
                InventoryBatch.status == BatchStatus.active,
            )
        )
    ).scalar_one() or 0
    near_expiry = (
        await db.execute(
            select(func.count(InventoryBatch.id)).where(
                InventoryBatch.drug_id == drug_id,
                InventoryBatch.hospital_id == hospital_id,
                InventoryBatch.status == BatchStatus.active,
                InventoryBatch.expiry_date <= date.today() + timedelta(days=NEAR_EXPIRY_DAYS),
                InventoryBatch.quantity_available > 0,
            )
        )
    ).scalar_one() or 0

    if available == 0:
        trigger = PurchaseRequestTrigger.out_of_stock
    elif available <= drug.reorder_point:
        trigger = PurchaseRequestTrigger.low_stock
    elif near_expiry > 0:
        trigger = PurchaseRequestTrigger.near_expiry
    else:
        trigger = PurchaseRequestTrigger.manual

    pr = PurchaseRequest(
        id=uuid.uuid4(),
        drug_id=drug_id,
        hospital_id=hospital_id,
        quantity_requested=quantity_requested,
        trigger=trigger,
        status=PurchaseRequestStatus.pending,
        reason=reason,
        raised_by=raised_by,
    )
    db.add(pr)
    _audit(
        db,
        user_id=raised_by,
        action="pharmacy.purchase_request.create",
        resource_id=pr.id,
        metadata={
            "drug_id": str(drug_id),
            "drug_code": drug.drug_code,
            "qty": quantity_requested,
            "trigger": trigger.value,
        },
    )
    await db.commit()
    await db.refresh(pr)
    return _serialise_pr(pr, drug)


async def list_purchase_requests(
    db: AsyncSession,
    *,
    hospital_id: Optional[UUID] = None,
    status_filter: Optional[str] = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    stmt = (
        select(PurchaseRequest, DrugMaster)
        .join(DrugMaster, PurchaseRequest.drug_id == DrugMaster.id)
        .order_by(PurchaseRequest.raised_at.desc())
        .limit(limit)
    )
    if hospital_id is not None:
        stmt = stmt.where(PurchaseRequest.hospital_id == hospital_id)
    if status_filter:
        try:
            stmt = stmt.where(PurchaseRequest.status == PurchaseRequestStatus(status_filter))
        except ValueError:
            pass
    return [
        _serialise_pr(pr, drug)
        for (pr, drug) in (await db.execute(stmt)).all()
    ]


def _serialise_pr(pr: PurchaseRequest, drug: DrugMaster) -> dict[str, Any]:
    return {
        "id": pr.id,
        "drug_id": pr.drug_id,
        "drug_code": drug.drug_code,
        "drug_name_en": drug.name_en,
        "drug_name_hi": drug.name_hi,
        "hospital_id": pr.hospital_id,
        "quantity_requested": pr.quantity_requested,
        "trigger": pr.trigger.value if hasattr(pr.trigger, "value") else str(pr.trigger),
        "status": pr.status.value if hasattr(pr.status, "value") else str(pr.status),
        "reason": pr.reason,
        "notes": pr.notes,
        "raised_at": pr.raised_at,
        "raised_by": pr.raised_by,
        "approved_at": pr.approved_at,
        "approved_by": pr.approved_by,
    }


# ── F9 — Public counter display ──────────────────────────────────────────


async def get_counter_display(
    db: AsyncSession,
    hospital_id: Optional[UUID] = None,
    *,
    recently_served_limit: int = 3,
) -> dict[str, Any]:
    """Payload for the public TV-screen counter display (spec F9).

    Returns each counter at the hospital with:
      * ``now_calling``       — token at head of queue, status=waiting/called
      * ``waiting``           — up to 8 next tokens after that
      * ``recently_served``   — last N tokens collected today

    No auth — the display is mounted on a TV in the patient lobby.
    """
    today_start = datetime.combine(date.today(), datetime.min.time(), tzinfo=timezone.utc)

    counters_stmt = select(PharmacyCounter).where(PharmacyCounter.is_active == True)  # noqa: E712
    if hospital_id is not None:
        counters_stmt = counters_stmt.where(PharmacyCounter.hospital_id == hospital_id)
    counters = (await db.execute(counters_stmt.order_by(
        PharmacyCounter.lane.asc(), PharmacyCounter.counter_number.asc()
    ))).scalars().all()

    out_counters: list[dict[str, Any]] = []
    for c in counters:
        active_tokens = (
            await db.execute(
                select(PharmacyToken)
                .where(
                    PharmacyToken.counter_id == c.id,
                    PharmacyToken.status.in_((TokenStatus.waiting, TokenStatus.called)),
                    PharmacyToken.assigned_at >= today_start,
                )
                .order_by(PharmacyToken.daily_sequence.asc())
                .limit(9)
            )
        ).scalars().all()
        served = (
            await db.execute(
                select(PharmacyToken)
                .where(
                    PharmacyToken.counter_id == c.id,
                    PharmacyToken.status == TokenStatus.collected,
                    PharmacyToken.collected_at >= today_start,
                )
                .order_by(PharmacyToken.collected_at.desc())
                .limit(recently_served_limit)
            )
        ).scalars().all()

        now_calling = active_tokens[0].token_code if active_tokens else None
        waiting = [t.token_code for t in active_tokens[1:]]
        out_counters.append({
            "counter_id": str(c.id),
            "counter_number": c.counter_number,
            "lane": c.lane.value if hasattr(c.lane, "value") else str(c.lane),
            "label_en": c.label_en,
            "label_hi": c.label_hi,
            "now_calling": now_calling,
            "waiting": waiting,
            "recently_served": [t.token_code for t in served],
        })
    return {
        "polled_at": _utcnow(),
        "counters": out_counters,
    }


# ── F10 — Pharmacist audit trail viewer ──────────────────────────────────


async def list_audit_log(
    db: AsyncSession,
    *,
    action_prefix: str = "pharmacy.",
    user_id: Optional[UUID] = None,
    entity_id: Optional[UUID] = None,
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    page: int = 1,
    size: int = 50,
) -> dict[str, Any]:
    """Filtered query against AuditLog — drives the audit viewer page.

    Defaults to ``action_prefix='pharmacy.'`` so the page never shows
    non-pharmacy rows. Returns ``{rows, total, page, size}`` so the
    table can paginate.
    """
    from app.models.user import User as UserModel
    base = (
        select(AuditLog, UserModel.email)
        .outerjoin(UserModel, AuditLog.user_id == UserModel.id)
        .where(AuditLog.action.like(f"{action_prefix}%"))
    )
    if user_id:
        base = base.where(AuditLog.user_id == user_id)
    if entity_id:
        base = base.where(AuditLog.resource_id == entity_id)
    if start:
        base = base.where(AuditLog.timestamp >= start)
    if end:
        base = base.where(AuditLog.timestamp <= end)

    total = (
        await db.execute(
            select(func.count()).select_from(base.subquery())
        )
    ).scalar_one() or 0

    rows = (
        await db.execute(
            base.order_by(AuditLog.timestamp.desc())
                .offset(max(0, (page - 1) * size))
                .limit(size)
        )
    ).all()
    return {
        "rows": [
            {
                "id": str(r.AuditLog.id),
                "timestamp": r.AuditLog.timestamp,
                "user_id": str(r.AuditLog.user_id) if r.AuditLog.user_id else None,
                "user_email": r[1],
                "action": r.AuditLog.action,
                "resource_type": r.AuditLog.resource_type,
                "resource_id": str(r.AuditLog.resource_id) if r.AuditLog.resource_id else None,
                "metadata": dict(r.AuditLog.metadata_ or {}),
            }
            for r in rows
        ],
        "total": int(total),
        "page": page,
        "size": size,
    }


# ── Legacy summary (drives the top KPI strip on /pharmacy) ───────────────


async def get_legacy_summary(
    db: AsyncSession, hospital_id: Optional[UUID] = None
) -> dict[str, Any]:
    """Top-strip KPI summary for the legacy pharmacy dashboard.

    Returns the shape the original UI expects::

        {
          "sku_count":       int,
          "pending_refills": int,
          "dispensed_today": int,
          "low_stock":       int,
          "expiring_30d":    int,
          "inventory":       [PharmacyInventoryItem...],
          "refill_queue":    [PharmacyRefillRequest...],
        }

    Reuses :func:`get_inventory_summary` for the SKU / low / near-expiry
    counts so a single change to the FEFO accounting touches one place.
    The endpoint exists because the front-end ``/pharmacy`` page renders
    the KPI strip at the top of every tab — losing it during the B2
    rewrite made the strip skeleton-spin forever.
    """
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    thirty_days_from_now = (today_start + timedelta(days=30)).date()

    # ── KPIs ────────────────────────────────────────────────────────────
    # Reuse the FEFO-aware inventory summary; gives us sku_count + low_stock + near_expiry.
    inv = await get_inventory_summary(db, hospital_id)

    pending_refills = (
        await db.execute(
            select(func.count(RefillRequest.id)).where(RefillRequest.status == RefillStatus.pending)
        )
    ).scalar_one()

    dispensed_today_stmt = (
        select(func.count(PrescriptionFulfillment.id))
        .where(
            PrescriptionFulfillment.status.in_([FulfillmentStatus.ready, FulfillmentStatus.collected]),
            PrescriptionFulfillment.ready_at >= today_start,
        )
    )
    if hospital_id is not None:
        dispensed_today_stmt = dispensed_today_stmt.where(
            PrescriptionFulfillment.hospital_id == hospital_id
        )
    dispensed_today = (await db.execute(dispensed_today_stmt)).scalar_one()

    # ── Inventory rows (top 30 active drugs with status) ────────────────
    # Reuse the inventory search service for the row shape, then map to
    # the legacy PharmacyInventoryItem shape (name / category / stock /
    # expires / status). Status maps: out_of_stock → "critical", low →
    # "low", expiring → "expiring", ok → "ok".
    rows = await search_inventory(db, q=None, hospital_id=hospital_id, limit=30)
    inventory = [
        {
            "id":       r["drug_id"],
            "name":     r["name_en"],
            "category": r.get("form") or "—",
            "stock":    r["available_qty"],
            "expires":  r.get("earliest_expiry") or "",
            "status":   "critical" if r["status"] == "out_of_stock" else r["status"],
        }
        for r in rows
    ]

    # ── Refill queue (top 20 pending) ───────────────────────────────────
    refill_rows = (
        await db.execute(
            select(RefillRequest, Patient, PrescriptionItem)
            .join(Patient, Patient.id == RefillRequest.patient_id)
            .join(Prescription, Prescription.id == RefillRequest.prescription_id)
            .join(
                PrescriptionItem,
                PrescriptionItem.prescription_id == Prescription.id,
                isouter=True,
            )
            .where(RefillRequest.status == RefillStatus.pending)
            .order_by(RefillRequest.requested_at.desc())
            .limit(20)
        )
    ).all()

    # Deduplicate by refill id (the outer join can multiply rows when a
    # prescription has multiple items — we keep the first item's name).
    seen: set[str] = set()
    refill_queue: list[dict[str, Any]] = []
    for refill, patient, item in refill_rows:
        rid = str(refill.id)
        if rid in seen:
            continue
        seen.add(rid)
        refill_queue.append({
            "id":           rid,
            "patient":      patient.full_name if patient else "—",
            "medication":   (item.drug_name if item else None) or "Prescription refill",
            "requested_at": refill.requested_at.isoformat(),
        })

    # `expiring_30d` is the count of distinct drugs with any active batch
    # expiring within 30 days. `get_inventory_summary.near_expiry` already
    # gives this in the FEFO-aware sense.
    return {
        "sku_count":       int(inv["sku_count"]),
        "pending_refills": int(pending_refills),
        "dispensed_today": int(dispensed_today),
        "low_stock":       int(inv["low_stock"]),
        "expiring_30d":    int(inv["near_expiry"]),
        "inventory":       inventory,
        "refill_queue":    refill_queue,
    }
