"""Lab order service — the L1-B order → collect → accession pipeline.

Business rules for the first operational slice of the Lab portal:

- **create_order** — a doctor (or front-desk) orders one or more tests for
  a patient. Each ordered test becomes a :class:`LabOrderItem` carrying its
  own SLA clock, derived from the test's ``tat_minutes`` scaled by the
  order priority (STAT is fastest). Panels are ordered as a single item;
  their components are expanded at result entry (L1-C).
- **collect_specimen** — a phlebotomist draws a sample, prints a barcode,
  and the order advances to ``collected``. The barcode is globally unique.
- **accession_specimen** — the lab receives the sample, assigns a durable
  accession number (``LAB-YYYYMMDD-NNNN``), and the order advances to
  ``received`` — ready for the worklist.
- **reject_specimen** — a sample that fails acceptance (haemolysed,
  insufficient, mislabelled …) is rejected and its items flagged for
  recollection.

Conventions (per services/CLAUDE.md): vendor-agnostic (no FastAPI
imports); raises standard exceptions (``ValueError`` → 400, ``LookupError``
→ 404) for the router to map; audit rows log UUIDs only, never PII; the
service owns its transaction (commits at the end of each mutation).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.billing_catalog import Tariff
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.lab_order import (
    LabOrder,
    LabOrderItem,
    LabOrderItemStatus,
    LabOrderPriority,
    LabOrderStatus,
)
from app.models.lab_specimen import (
    LabSpecimen,
    SpecimenRejectionReason,
    SpecimenStatus,
)
from app.models.patient import Patient
from app.models.test_catalog import TestCatalog

log = structlog.get_logger()


# STAT turnaround is tightest; routine uses the catalogue's full TAT.
_PRIORITY_SLA_MULTIPLIER: dict[LabOrderPriority, float] = {
    LabOrderPriority.stat: 0.25,
    LabOrderPriority.urgent: 0.5,
    LabOrderPriority.routine: 1.0,
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _audit(
    db: AsyncSession,
    *,
    user_id: Optional[UUID],
    action: str,
    resource_type: str,
    resource_id: UUID,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Append-only audit row. Caller commits the same txn (UUIDs only)."""
    db.add(AuditLog(
        id=uuid.uuid4(),
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        metadata_=metadata or {},
    ))


def _parse_priority(value: str) -> LabOrderPriority:
    try:
        return LabOrderPriority(value)
    except ValueError as exc:
        raise ValueError(
            f"Invalid priority '{value}'. Use routine | urgent | stat."
        ) from exc


def _sla_seconds(tat_minutes: int, priority: LabOrderPriority) -> int:
    return max(60, int(tat_minutes * 60 * _PRIORITY_SLA_MULTIPLIER[priority]))


# ── Catalogue ─────────────────────────────────────────────────────────────


async def list_catalog(
    db: AsyncSession,
    *,
    department: str | None = None,
    q: str | None = None,
    active_only: bool = True,
) -> list[dict[str, Any]]:
    """Return orderable tests/panels, with each row's resolved price."""
    stmt = select(TestCatalog, Tariff.base_price_paise).outerjoin(
        Tariff, TestCatalog.tariff_id == Tariff.id
    )
    if active_only:
        stmt = stmt.where(TestCatalog.is_active.is_(True))
    if department:
        stmt = stmt.where(TestCatalog.department == department)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            func.lower(TestCatalog.name_en).like(like)
            | func.lower(TestCatalog.code).like(like)
        )
    stmt = stmt.order_by(TestCatalog.is_panel.desc(), TestCatalog.name_en.asc())

    rows = (await db.execute(stmt)).all()
    return [
        {
            "id": tc.id,
            "code": tc.code,
            "loinc_code": tc.loinc_code,
            "name_en": tc.name_en,
            "name_hi": tc.name_hi,
            "department": tc.department.value,
            "specimen_type": tc.specimen_type,
            "container_type": tc.container_type,
            "unit": tc.unit,
            "tat_minutes": tc.tat_minutes,
            "is_panel": tc.is_panel,
            "requires_fasting": tc.requires_fasting,
            "price_paise": price,
        }
        for tc, price in rows
    ]


# ── Order creation ──────────────────────────────────────────────────────────


async def create_order(
    db: AsyncSession,
    *,
    patient_id: UUID,
    test_ids: list[UUID],
    priority: str = "routine",
    ordered_by: UUID | None = None,
    encounter_id: UUID | None = None,
    hospital_id: UUID | None = None,
    account_id: UUID | None = None,
    clinical_notes: str | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Create a lab order with one item per ordered test.

    Raises:
        LookupError: patient not found.
        ValueError: empty / unknown / inactive test ids, or bad priority.
    """
    if not test_ids:
        raise ValueError("At least one test must be ordered.")

    prio = _parse_priority(priority)

    patient = (
        await db.execute(select(Patient).where(Patient.id == patient_id))
    ).scalar_one_or_none()
    if patient is None:
        raise LookupError("Patient not found")

    # De-dupe while preserving order, then resolve every test in one query.
    unique_ids = list(dict.fromkeys(test_ids))
    tests = {
        t.id: t
        for t in (
            await db.execute(select(TestCatalog).where(TestCatalog.id.in_(unique_ids)))
        ).scalars().all()
    }
    missing = [str(tid) for tid in unique_ids if tid not in tests]
    if missing:
        raise ValueError(f"Unknown test id(s): {', '.join(missing)}")
    inactive = [str(tid) for tid, t in tests.items() if not t.is_active]
    if inactive:
        raise ValueError(f"Inactive test id(s): {', '.join(inactive)}")

    now = _now()
    order = LabOrder(
        id=uuid.uuid4(),
        patient_id=patient_id,
        encounter_id=encounter_id,
        ordered_by=ordered_by,
        hospital_id=hospital_id,
        account_id=account_id,
        priority=prio,
        status=LabOrderStatus.ordered,
        clinical_notes=clinical_notes,
        fasting_confirmed=False,
        created_by=user_id,
    )
    db.add(order)

    for tid in unique_ids:
        tc = tests[tid]
        db.add(LabOrderItem(
            id=uuid.uuid4(),
            order_id=order.id,
            test_id=tid,
            status=LabOrderItemStatus.ordered,
            sla_target_seconds=_sla_seconds(tc.tat_minutes, prio),
            queued_at=now,
        ))

    _audit(
        db,
        user_id=user_id,
        action="lab.order.create",
        resource_type="lab_order",
        resource_id=order.id,
        metadata={
            "test_count": len(unique_ids),
            "priority": prio.value,
            "hospital_id": str(hospital_id) if hospital_id else None,
        },
    )
    await db.commit()
    log.info("lab_order_created", order_id=str(order.id), tests=len(unique_ids), priority=prio.value)
    return await get_order_detail(db, order.id)  # type: ignore[return-value]


# ── Specimen collection ───────────────────────────────────────────────────


async def collect_specimen(
    db: AsyncSession,
    *,
    order_id: UUID,
    barcode: str,
    container_type: str | None = None,
    collection_site: str | None = None,
    fasting_confirmed: bool | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Draw + barcode a sample for an order; advance it to ``collected``.

    Raises:
        LookupError: order not found.
        ValueError: order cancelled, barcode missing, or barcode already used.
    """
    barcode = (barcode or "").strip()
    if not barcode:
        raise ValueError("A specimen barcode is required.")

    order = (
        await db.execute(select(LabOrder).where(LabOrder.id == order_id))
    ).scalar_one_or_none()
    if order is None:
        raise LookupError("Lab order not found")
    if order.status == LabOrderStatus.cancelled:
        raise ValueError("This order was cancelled — no specimen can be collected.")

    clash = (
        await db.execute(select(LabSpecimen.id).where(LabSpecimen.barcode == barcode))
    ).scalar_one_or_none()
    if clash is not None:
        raise ValueError(f"Barcode '{barcode}' is already in use.")

    now = _now()
    specimen = LabSpecimen(
        id=uuid.uuid4(),
        order_id=order_id,
        barcode=barcode,
        container_type=container_type,
        collection_site=collection_site,
        collected_by=user_id,
        collected_at=now,
        status=SpecimenStatus.collected,
    )
    db.add(specimen)

    if fasting_confirmed is not None:
        order.fasting_confirmed = fasting_confirmed
    order.status = LabOrderStatus.collected

    items = (
        await db.execute(select(LabOrderItem).where(LabOrderItem.order_id == order_id))
    ).scalars().all()
    for item in items:
        # Don't drag rejected items back into the collected lane.
        if item.status in (LabOrderItemStatus.ordered,):
            item.status = LabOrderItemStatus.collected
            item.collected_at = now

    _audit(
        db,
        user_id=user_id,
        action="lab.specimen.collect",
        resource_type="lab_specimen",
        resource_id=specimen.id,
        metadata={"order_id": str(order_id)},
    )
    await db.commit()
    log.info("lab_specimen_collected", order_id=str(order_id), specimen_id=str(specimen.id))
    return await get_order_detail(db, order_id)  # type: ignore[return-value]


# ── Accessioning ────────────────────────────────────────────────────────────


async def _next_accession_number(db: AsyncSession) -> str:
    """Generate the next ``LAB-YYYYMMDD-NNNN`` accession for today."""
    prefix = f"LAB-{date.today():%Y%m%d}-"
    used = (
        await db.execute(
            select(func.count())
            .select_from(LabSpecimen)
            .where(LabSpecimen.accession_number.like(f"{prefix}%"))
        )
    ).scalar_one()
    return f"{prefix}{used + 1:04d}"


async def _resolve_specimen(
    db: AsyncSession, *, barcode: str | None, specimen_id: UUID | None
) -> LabSpecimen:
    if specimen_id is not None:
        spec = (
            await db.execute(select(LabSpecimen).where(LabSpecimen.id == specimen_id))
        ).scalar_one_or_none()
    elif barcode:
        spec = (
            await db.execute(
                select(LabSpecimen).where(LabSpecimen.barcode == barcode.strip())
            )
        ).scalar_one_or_none()
    else:
        raise ValueError("Provide a specimen barcode or id.")
    if spec is None:
        raise LookupError("Specimen not found")
    return spec


async def accession_specimen(
    db: AsyncSession,
    *,
    barcode: str | None = None,
    specimen_id: UUID | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Receive a collected specimen into the lab; assign an accession number.

    Raises:
        LookupError: specimen not found.
        ValueError: specimen not in a collected state.
    """
    spec = await _resolve_specimen(db, barcode=barcode, specimen_id=specimen_id)
    if spec.status == SpecimenStatus.rejected:
        raise ValueError("This specimen was rejected — a fresh sample is needed.")
    if spec.status == SpecimenStatus.received:
        raise ValueError("This specimen is already accessioned.")
    if spec.status != SpecimenStatus.collected:
        raise ValueError("Only a collected specimen can be accessioned.")

    now = _now()
    spec.accession_number = await _next_accession_number(db)
    spec.status = SpecimenStatus.received
    spec.received_by = user_id
    spec.received_at = now

    order = (
        await db.execute(select(LabOrder).where(LabOrder.id == spec.order_id))
    ).scalar_one()
    order.status = LabOrderStatus.received
    items = (
        await db.execute(select(LabOrderItem).where(LabOrderItem.order_id == order.id))
    ).scalars().all()
    for item in items:
        if item.status == LabOrderItemStatus.collected:
            item.status = LabOrderItemStatus.received
            item.received_at = now

    _audit(
        db,
        user_id=user_id,
        action="lab.specimen.accession",
        resource_type="lab_specimen",
        resource_id=spec.id,
        metadata={"order_id": str(spec.order_id), "accession_number": spec.accession_number},
    )
    await db.commit()
    log.info(
        "lab_specimen_accessioned",
        specimen_id=str(spec.id),
        accession_number=spec.accession_number,
    )
    return await get_order_detail(db, spec.order_id)  # type: ignore[return-value]


async def reject_specimen(
    db: AsyncSession,
    *,
    specimen_id: UUID,
    reason: str,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Reject a specimen and flag its order items for recollection.

    Raises:
        LookupError: specimen not found.
        ValueError: unknown reason, or specimen already received/rejected.
    """
    try:
        reason_enum = SpecimenRejectionReason(reason)
    except ValueError as exc:
        valid = ", ".join(r.value for r in SpecimenRejectionReason)
        raise ValueError(f"Invalid rejection reason. Use one of: {valid}.") from exc

    spec = (
        await db.execute(select(LabSpecimen).where(LabSpecimen.id == specimen_id))
    ).scalar_one_or_none()
    if spec is None:
        raise LookupError("Specimen not found")
    if spec.status == SpecimenStatus.rejected:
        raise ValueError("This specimen is already rejected.")
    if spec.status == SpecimenStatus.received:
        raise ValueError("This specimen is already accessioned — reject before receiving.")

    spec.status = SpecimenStatus.rejected
    spec.rejection_reason = reason_enum

    items = (
        await db.execute(select(LabOrderItem).where(LabOrderItem.order_id == spec.order_id))
    ).scalars().all()
    for item in items:
        if item.status in (LabOrderItemStatus.collected, LabOrderItemStatus.ordered):
            item.status = LabOrderItemStatus.rejected

    _audit(
        db,
        user_id=user_id,
        action="lab.specimen.reject",
        resource_type="lab_specimen",
        resource_id=spec.id,
        metadata={"order_id": str(spec.order_id), "reason": reason_enum.value},
    )
    await db.commit()
    log.info("lab_specimen_rejected", specimen_id=str(spec.id), reason=reason_enum.value)
    return await get_order_detail(db, spec.order_id)  # type: ignore[return-value]


# ── Reads ─────────────────────────────────────────────────────────────────


async def list_orders(
    db: AsyncSession,
    *,
    hospital_id: UUID | None = None,
    order_status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> list[dict[str, Any]]:
    """List orders (newest first) for the worklist / collection screens."""
    item_count = (
        select(LabOrderItem.order_id, func.count().label("n"))
        .group_by(LabOrderItem.order_id)
        .subquery()
    )
    stmt = (
        select(LabOrder, Patient.full_name, func.coalesce(item_count.c.n, 0))
        .outerjoin(Patient, LabOrder.patient_id == Patient.id)
        .outerjoin(item_count, item_count.c.order_id == LabOrder.id)
    )
    if hospital_id:
        stmt = stmt.where(LabOrder.hospital_id == hospital_id)
    if order_status:
        stmt = stmt.where(LabOrder.status == order_status)
    stmt = stmt.order_by(LabOrder.created_at.desc()).offset((page - 1) * size).limit(size)

    rows = (await db.execute(stmt)).all()
    return [
        {
            "id": order.id,
            "patient_name": name,
            "priority": order.priority.value,
            "status": order.status.value,
            "test_count": int(count),
            "created_at": order.created_at,
        }
        for order, name, count in rows
    ]


async def get_order_detail(db: AsyncSession, order_id: UUID) -> dict[str, Any] | None:
    """Full order payload — patient, items (with test names), specimens."""
    order = (
        await db.execute(select(LabOrder).where(LabOrder.id == order_id))
    ).scalar_one_or_none()
    if order is None:
        return None

    patient = (
        await db.execute(select(Patient).where(Patient.id == order.patient_id))
    ).scalar_one_or_none()
    doctor = None
    if order.ordered_by:
        doctor = (
            await db.execute(select(Doctor).where(Doctor.id == order.ordered_by))
        ).scalar_one_or_none()
    hospital = None
    if order.hospital_id:
        hospital = (
            await db.execute(select(Hospital).where(Hospital.id == order.hospital_id))
        ).scalar_one_or_none()

    item_rows = (
        await db.execute(
            select(LabOrderItem, TestCatalog)
            .join(TestCatalog, LabOrderItem.test_id == TestCatalog.id)
            .where(LabOrderItem.order_id == order_id)
            .order_by(TestCatalog.name_en.asc())
        )
    ).all()
    # Map each order item → its report (for the NABL print link, L3-D).
    from app.models.lab_report import LabReport

    report_by_item = {
        r[0]: r[1]
        for r in (
            await db.execute(
                select(LabReport.lab_order_item_id, LabReport.id).where(
                    LabReport.lab_order_id == order_id
                )
            )
        ).all()
        if r[0] is not None
    }
    items = [
        {
            "id": it.id,
            "test_id": it.test_id,
            "test_code": tc.code,
            "test_name_en": tc.name_en,
            "test_name_hi": tc.name_hi,
            "department": tc.department.value,
            "status": it.status.value,
            "sla_target_seconds": it.sla_target_seconds,
            "queued_at": it.queued_at,
            "collected_at": it.collected_at,
            "received_at": it.received_at,
            "result_at": it.result_at,
            "validated_at": it.validated_at,
            "released_at": it.released_at,
            "tat_seconds": it.tat_seconds,
            "referred_to": it.referred_to,
            "report_id": report_by_item.get(it.id),
        }
        for it, tc in item_rows
    ]

    specimens = (
        await db.execute(
            select(LabSpecimen)
            .where(LabSpecimen.order_id == order_id)
            .order_by(LabSpecimen.created_at.asc())
        )
    ).scalars().all()
    specimen_out = [
        {
            "id": s.id,
            "barcode": s.barcode,
            "accession_number": s.accession_number,
            "container_type": s.container_type,
            "collection_site": s.collection_site,
            "status": s.status.value,
            "rejection_reason": s.rejection_reason.value if s.rejection_reason else None,
            "collected_at": s.collected_at,
            "received_at": s.received_at,
        }
        for s in specimens
    ]

    return {
        "id": order.id,
        "patient_id": order.patient_id,
        "patient_name": patient.full_name if patient else None,
        "priority": order.priority.value,
        "status": order.status.value,
        "clinical_notes": order.clinical_notes,
        "fasting_confirmed": order.fasting_confirmed,
        "collection_type": order.collection_type,
        "home_address": order.home_address,
        "scheduled_at": order.scheduled_at,
        "ordered_by_name": doctor.full_name if doctor else None,
        "hospital_name": hospital.name_en if hospital else None,
        "account_id": order.account_id,
        "created_at": order.created_at,
        "items": items,
        "specimens": specimen_out,
    }


# ── Home collection + referral / send-out (L3-C) ────────────────────────────


async def schedule_home_collection(
    db: AsyncSession,
    *,
    order_id: UUID,
    home_address: str,
    scheduled_at: datetime | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Flag an order for home collection with an address + optional slot.

    Raises:
        LookupError: order not found.
        ValueError: order already collected, or empty address.
    """
    if not (home_address or "").strip():
        raise ValueError("A home-collection address is required.")
    order = (
        await db.execute(select(LabOrder).where(LabOrder.id == order_id))
    ).scalar_one_or_none()
    if order is None:
        raise LookupError("Lab order not found")
    if order.status != LabOrderStatus.ordered:
        raise ValueError("Home collection can only be scheduled before collection.")

    order.collection_type = "home"
    order.home_address = home_address.strip()
    order.scheduled_at = scheduled_at
    _audit(
        db, user_id=user_id, action="lab.order.home_collection",
        resource_type="lab_order", resource_id=order.id,
        metadata={"scheduled_at": scheduled_at.isoformat() if scheduled_at else None},
    )
    await db.commit()
    log.info("lab_home_collection_scheduled", order_id=str(order_id))
    return await get_order_detail(db, order_id)  # type: ignore[return-value]


async def list_home_collections(
    db: AsyncSession, *, hospital_id: UUID | None = None
) -> list[dict[str, Any]]:
    """Pending home-collection orders for the phlebotomy worklist."""
    stmt = (
        select(LabOrder, Patient.full_name)
        .outerjoin(Patient, LabOrder.patient_id == Patient.id)
        .where(
            LabOrder.collection_type == "home",
            LabOrder.status == LabOrderStatus.ordered,
        )
    )
    if hospital_id:
        stmt = stmt.where(LabOrder.hospital_id == hospital_id)
    stmt = stmt.order_by(LabOrder.scheduled_at.asc().nullslast())
    rows = (await db.execute(stmt)).all()
    return [
        {
            "id": order.id,
            "patient_name": name,
            "priority": order.priority.value,
            "status": order.status.value,
            "home_address": order.home_address,
            "scheduled_at": order.scheduled_at,
            "created_at": order.created_at,
        }
        for order, name in rows
    ]


async def refer_item(
    db: AsyncSession,
    *,
    order_item_id: UUID,
    external_lab: str,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Mark a test as a send-out to an external/referral lab.

    Raises:
        LookupError: item not found.
        ValueError: empty lab name, or item already released.
    """
    if not (external_lab or "").strip():
        raise ValueError("An external lab name is required.")
    item = (
        await db.execute(select(LabOrderItem).where(LabOrderItem.id == order_item_id))
    ).scalar_one_or_none()
    if item is None:
        raise LookupError("Lab order item not found")
    if item.status in (LabOrderItemStatus.released, LabOrderItemStatus.cancelled):
        raise ValueError("This test is already finalised and can't be referred.")

    item.referred_to = external_lab.strip()
    item.status = LabOrderItemStatus.referred
    _audit(
        db, user_id=user_id, action="lab.item.refer",
        resource_type="lab_order_item", resource_id=item.id,
        metadata={"external_lab": external_lab.strip()},
    )
    await db.commit()
    log.info("lab_item_referred", item_id=str(order_item_id), lab=external_lab.strip())
    return await get_order_detail(db, item.order_id)  # type: ignore[return-value]


# ── Patient live tracker (L1-E) ─────────────────────────────────────────────

# Coarse 5-step progress shown to the patient (mirrors the pharmacy tracker).
_TRACKER_STEPS = ["ordered", "collected", "received", "in_progress", "ready"]
_TRACKER_STEP_INDEX: dict[str, int] = {
    LabOrderStatus.ordered.value: 0,
    LabOrderStatus.collected.value: 1,
    LabOrderStatus.received.value: 2,
    LabOrderStatus.in_progress.value: 3,
    LabOrderStatus.validated.value: 4,
    LabOrderStatus.released.value: 4,
}


async def get_patient_tracker(db: AsyncSession, patient_id: UUID) -> list[dict[str, Any]]:
    """In-flight lab orders for a patient, with a step index for the tracker.

    Released and cancelled orders drop off the tracker — released reports
    surface in the patient's lab-reports list instead.
    """
    orders = (
        await db.execute(
            select(LabOrder)
            .where(
                LabOrder.patient_id == patient_id,
                LabOrder.status.notin_([LabOrderStatus.released, LabOrderStatus.cancelled]),
            )
            .order_by(LabOrder.created_at.desc())
        )
    ).scalars().all()

    out: list[dict[str, Any]] = []
    for order in orders:
        hospital = None
        if order.hospital_id:
            hospital = (
                await db.execute(select(Hospital).where(Hospital.id == order.hospital_id))
            ).scalar_one_or_none()
        item_rows = (
            await db.execute(
                select(LabOrderItem, TestCatalog)
                .join(TestCatalog, LabOrderItem.test_id == TestCatalog.id)
                .where(LabOrderItem.order_id == order.id)
                .order_by(TestCatalog.name_en.asc())
            )
        ).all()
        out.append({
            "id": order.id,
            "priority": order.priority.value,
            "status": order.status.value,
            "step": _TRACKER_STEP_INDEX.get(order.status.value, 0),
            "total_steps": len(_TRACKER_STEPS),
            "created_at": order.created_at,
            "hospital_name": hospital.name_en if hospital else None,
            "tests": [
                {
                    "test_name_en": tc.name_en,
                    "test_name_hi": tc.name_hi,
                    "status": it.status.value,
                }
                for it, tc in item_rows
            ],
        })
    return out


# ── Audit feed (L1-E) ───────────────────────────────────────────────────────


async def list_audit_log(
    db: AsyncSession,
    *,
    action_prefix: str = "lab.",
    user_id: UUID | None = None,
    entity_id: UUID | None = None,
    page: int = 1,
    size: int = 50,
) -> dict[str, Any]:
    """Filtered query against AuditLog — drives the lab audit viewer.

    Defaults to ``action_prefix='lab.'`` so the page only shows lab rows.
    Returns ``{rows, total, page, size}`` for pagination.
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

    total = (
        await db.execute(select(func.count()).select_from(base.subquery()))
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


# ── Dashboard metrics + public display board (L2-D) ─────────────────────────


_ACTIVE_ITEM_STATES = [
    LabOrderItemStatus.ordered,
    LabOrderItemStatus.collected,
    LabOrderItemStatus.received,
    LabOrderItemStatus.in_progress,
    LabOrderItemStatus.resulted,
]


async def get_dashboard_metrics(
    db: AsyncSession, *, hospital_id: UUID | None = None
) -> dict[str, Any]:
    """KPI roll-up for the lab worklist header + TAT panel."""
    from datetime import time as _time

    from app.models.lab_report import LabReport, LabReportStatus

    def _order_scope(stmt):
        return stmt.where(LabOrder.hospital_id == hospital_id) if hospital_id else stmt

    async def _order_count(*statuses: LabOrderStatus) -> int:
        stmt = _order_scope(
            select(func.count()).select_from(LabOrder).where(LabOrder.status.in_(statuses))
        )
        return int((await db.execute(stmt)).scalar_one() or 0)

    pending_collection = await _order_count(LabOrderStatus.ordered)
    in_lab = await _order_count(LabOrderStatus.received, LabOrderStatus.in_progress)

    # Awaiting pathologist sign-out.
    rep_stmt = select(func.count()).select_from(LabReport).where(
        LabReport.status == LabReportStatus.results_entered
    )
    if hospital_id:
        rep_stmt = rep_stmt.where(LabReport.hospital_id == hospital_id)
    awaiting_signout = int((await db.execute(rep_stmt)).scalar_one() or 0)

    # Released today + average turnaround (released items, today).
    start_of_day = datetime.combine(date.today(), _time.min, tzinfo=timezone.utc)
    rel_stmt = (
        select(func.count(), func.avg(LabOrderItem.tat_seconds))
        .select_from(LabOrderItem)
        .join(LabOrder, LabOrderItem.order_id == LabOrder.id)
        .where(
            LabOrderItem.status == LabOrderItemStatus.released,
            LabOrderItem.released_at >= start_of_day,
        )
    )
    if hospital_id:
        rel_stmt = rel_stmt.where(LabOrder.hospital_id == hospital_id)
    released_today, avg_tat = (await db.execute(rel_stmt)).one()
    avg_tat_minutes = round((avg_tat or 0) / 60, 1) if avg_tat else 0.0

    # SLA breaches among still-active items (queued past their target).
    now = _now()
    active_stmt = (
        select(LabOrderItem.queued_at, LabOrderItem.sla_target_seconds)
        .join(LabOrder, LabOrderItem.order_id == LabOrder.id)
        .where(LabOrderItem.status.in_(_ACTIVE_ITEM_STATES))
    )
    if hospital_id:
        active_stmt = active_stmt.where(LabOrder.hospital_id == hospital_id)
    breaches = 0
    for queued_at, target in (await db.execute(active_stmt)).all():
        if queued_at is None:
            continue
        anchor = queued_at if queued_at.tzinfo else queued_at.replace(tzinfo=timezone.utc)
        if (now - anchor).total_seconds() > (target or 0):
            breaches += 1

    return {
        "pending_collection": pending_collection,
        "in_lab": in_lab,
        "awaiting_signout": awaiting_signout,
        "released_today": int(released_today or 0),
        "avg_tat_minutes": avg_tat_minutes,
        "sla_breaches": breaches,
    }


async def get_display_board(
    db: AsyncSession, *, hospital_id: UUID | None = None, limit: int = 12
) -> dict[str, Any]:
    """Public waiting-area board: recently-ready reports (no patient PII).

    Shows accession number + panel only — never a name — so it is safe on an
    unattended screen. Plus live stage counts.
    """
    from app.models.lab_report import LabReport, LabReportStatus

    stmt = (
        select(LabReport.accession_number, LabReport.panel_name, LabReport.released_at)
        .where(LabReport.status.in_([LabReportStatus.released, LabReportStatus.viewed]))
        .order_by(LabReport.released_at.desc())
        .limit(limit)
    )
    if hospital_id:
        stmt = stmt.where(LabReport.hospital_id == hospital_id)
    ready = [
        {
            "accession_number": acc,
            "panel_name": panel,
            "released_at": rel,
        }
        for acc, panel, rel in (await db.execute(stmt)).all()
        if acc
    ]

    metrics = await get_dashboard_metrics(db, hospital_id=hospital_id)
    return {
        "ready": ready,
        "in_lab": metrics["in_lab"],
        "awaiting_signout": metrics["awaiting_signout"],
        "released_today": metrics["released_today"],
    }
