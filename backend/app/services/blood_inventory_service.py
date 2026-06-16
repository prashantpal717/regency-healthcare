"""Blood Bank — donations, component separation, screening, and inventory (Phase 1).

Vendor-agnostic business logic for the supply side of the blood bank:

    record_donation   — log a whole-blood collection + pre-donation vitals.
    separate_units     — split one bag into 1..N quarantined component units.
    enter_screening    — capture confirmatory ABO + the 5 mandatory TTI markers.
    review_screening   — the HITL release gate: accept (units → available) or
                         reject (units + donation → discarded).
    list_units         — FEFO-ordered inventory, with expiry sweep.
    discard_unit       — wastage / damage off-ramp.
    get_metrics        — dashboard KPI roll-up + stock grid.

Component shelf life is enforced here (``COMPONENT_SHELF_LIFE_DAYS``) — the
expiry date is stamped at separation. ``sweep_expired`` lazily flips
past-expiry ``available`` units to ``expired`` whenever inventory is read, so
the board stays accurate without a background job (that is a Phase 3 concern).

No FastAPI imports. Mutations append append-only ``audit_logs`` rows.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.blood_bank import (
    BloodDonation,
    BloodDonor,
    BloodRequest,
    BloodRequestStatus,
    BloodUnit,
    BloodUnitStatus,
    ComponentType,
    DonationScreening,
    DonationStatus,
    DonationType,
    DonorStatus,
    ScreeningResult,
    ScreeningStatus,
)

log = structlog.get_logger()

# Component shelf life in days (whole-blood/PRBC in CPDA-1; platelets 5 days).
COMPONENT_SHELF_LIFE_DAYS: dict[ComponentType, int] = {
    ComponentType.whole_blood: 35,
    ComponentType.prbc: 42,
    ComponentType.ffp: 365,
    ComponentType.platelet: 5,
    ComponentType.cryoprecipitate: 365,
    ComponentType.prp: 5,
}

# Default fill volume (ml) per component when the technician doesn't enter one.
_DEFAULT_VOLUME_ML: dict[ComponentType, int] = {
    ComponentType.whole_blood: 450,
    ComponentType.prbc: 280,
    ComponentType.ffp: 220,
    ComponentType.platelet: 50,
    ComponentType.cryoprecipitate: 30,
    ComponentType.prp: 50,
}

# Unit-number prefix per component (printed on the bag label).
_UNIT_PREFIX: dict[ComponentType, str] = {
    ComponentType.whole_blood: "WB",
    ComponentType.prbc: "PRBC",
    ComponentType.ffp: "FFP",
    ComponentType.platelet: "PLT",
    ComponentType.cryoprecipitate: "CRYO",
    ComponentType.prp: "PRP",
}

# Units expiring within this many days are flagged on the dashboard.
EXPIRING_SOON_DAYS = 7

# The five mandatory TTI markers (Drugs & Cosmetics Act, Schedule F XII-B).
_TTI_MARKERS = ("hiv", "hbsag", "hcv", "syphilis", "malaria")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    """Coerce a possibly tz-naive datetime to UTC-aware.

    SQLite returns naive datetimes for ``DateTime(timezone=True)`` columns, so
    arithmetic against a tz-aware ``now()`` would raise. Mirrors the
    normalisation used in ``lab_result_service``.
    """
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _audit(
    db: AsyncSession,
    *,
    user_id: Optional[UUID],
    action: str,
    resource_type: str,
    resource_id: UUID,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


async def _next_code(db: AsyncSession, model: Any, column: Any, prefix: str) -> str:
    count = (await db.execute(select(func.count(model.id)))).scalar_one()
    return f"{prefix}-{count + 1:06d}"


# ── Donations ─────────────────────────────────────────────────────────────────


async def record_donation(
    db: AsyncSession,
    *,
    data: dict[str, Any],
    user_id: Optional[UUID] = None,
) -> BloodDonation:
    """Record a whole-blood collection from an eligible donor.

    Snapshots the donor's blood group, advances the donor's eligibility clock
    (``last_donation_date`` + ``total_donations``), and opens a pending
    :class:`DonationScreening` row. Raises ``ValueError`` if the donor is not
    eligible to donate.
    """
    donor = (
        await db.execute(select(BloodDonor).where(BloodDonor.id == data["donor_id"]))
    ).scalar_one_or_none()
    if donor is None:
        raise LookupError("Donor not found")

    # Re-check eligibility server-side — the UI guard is advisory only.
    from app.services.blood_donor_service import compute_eligibility

    verdict = compute_eligibility(donor)
    if not verdict["eligible"]:
        raise ValueError("Donor not eligible: " + "; ".join(verdict["reasons"]))

    now = _now()
    donation = BloodDonation(
        donation_code=await _next_code(db, BloodDonation, BloodDonation.donation_code, "DON"),
        donor_id=donor.id,
        hospital_id=data.get("hospital_id") or donor.registered_hospital_id,
        donation_type=data.get("donation_type", DonationType.voluntary),
        donation_date=now,
        bag_number=data.get("bag_number"),
        blood_group=donor.blood_group,
        volume_ml=data.get("volume_ml"),
        hemoglobin=data.get("hemoglobin"),
        bp_systolic=data.get("bp_systolic"),
        bp_diastolic=data.get("bp_diastolic"),
        pulse=data.get("pulse"),
        weight_kg=data.get("weight_kg"),
        temperature_c=data.get("temperature_c"),
        status=DonationStatus.collected,
        camp_name=data.get("camp_name"),
        camp_id=data.get("camp_id"),
        collected_by=user_id,
        notes=data.get("notes"),
    )
    db.add(donation)
    await db.flush()

    # Open the screening record (markers pending) for this donation.
    db.add(
        DonationScreening(
            donation_id=donation.id,
            abo_group=donor.blood_group,
            status=ScreeningStatus.pending,
        )
    )

    # Advance the donor's donation history + eligibility clock.
    donor.last_donation_date = now.date()
    donor.total_donations = (donor.total_donations or 0) + 1

    _audit(
        db,
        user_id=user_id,
        action="blood_bank.donation.record",
        resource_type="blood_donation",
        resource_id=donation.id,
        metadata={"donation_code": donation.donation_code, "donor_id": str(donor.id)},
    )
    await db.commit()
    log.info("blood_donation_recorded", donation_id=str(donation.id))
    return donation


async def separate_units(
    db: AsyncSession,
    *,
    donation_id: UUID,
    components: list[dict[str, Any]],
    user_id: Optional[UUID] = None,
) -> BloodDonation:
    """Split a collected donation into 1..N quarantined component units.

    Each unit gets a component-specific expiry (``COMPONENT_SHELF_LIFE_DAYS``)
    stamped from the donation date. Units start in ``quarantine`` and only
    become issuable after the screening HITL gate releases them.
    """
    donation = await _get_donation(db, donation_id)
    if donation.status not in (DonationStatus.collected, DonationStatus.separated):
        raise ValueError(
            f"Cannot separate a donation in status '{donation.status.value}'"
        )
    if donation.blood_group is None:
        raise ValueError("Donation has no blood group; set the donor's group first")

    for spec in components:
        comp: ComponentType = spec["component_type"]
        shelf_days = COMPONENT_SHELF_LIFE_DAYS[comp]
        unit = BloodUnit(
            unit_number=await _next_code(db, BloodUnit, BloodUnit.unit_number, _UNIT_PREFIX[comp]),
            donation_id=donation.id,
            hospital_id=donation.hospital_id,
            component_type=comp,
            blood_group=donation.blood_group,
            volume_ml=spec.get("volume_ml") or _DEFAULT_VOLUME_ML[comp],
            collected_at=donation.donation_date,
            expiry_date=donation.donation_date + timedelta(days=shelf_days),
            status=BloodUnitStatus.quarantine,
            storage_location=spec.get("storage_location"),
        )
        db.add(unit)

    donation.status = DonationStatus.separated
    _audit(
        db,
        user_id=user_id,
        action="blood_bank.donation.separate",
        resource_type="blood_donation",
        resource_id=donation.id,
        metadata={"components": [s["component_type"].value for s in components]},
    )
    await db.commit()
    log.info("blood_units_separated", donation_id=str(donation.id), n=len(components))
    return donation


# ── Screening (self-contained typing + TTI, HITL release gate) ────────────────


async def enter_screening(
    db: AsyncSession,
    *,
    donation_id: UUID,
    data: dict[str, Any],
    user_id: Optional[UUID] = None,
) -> DonationScreening:
    """Record confirmatory ABO + the five TTI markers for a donation.

    Leaves the screening in ``entered`` status, awaiting officer review. Does
    NOT itself release any unit — that is the human-in-the-loop gate
    (:func:`review_screening`). No auto-release of AI/automated output.
    """
    screening = await _get_screening(db, donation_id)
    if screening.status in (ScreeningStatus.passed, ScreeningStatus.failed):
        raise ValueError("Screening already finalised for this donation")

    if data.get("abo_group") is not None:
        screening.abo_group = data["abo_group"]
    for marker in _TTI_MARKERS:
        if marker in data and data[marker] is not None:
            setattr(screening, marker, data[marker])
    if data.get("remarks") is not None:
        screening.remarks = data["remarks"]
    screening.status = ScreeningStatus.entered
    screening.tested_by = user_id
    screening.tested_at = _now()

    _audit(
        db,
        user_id=user_id,
        action="blood_bank.screening.enter",
        resource_type="blood_donation_screening",
        resource_id=screening.id,
        metadata={"has_reactive": _has_reactive(screening)},
    )
    await db.commit()
    log.info("blood_screening_entered", donation_id=str(donation_id))
    return screening


async def review_screening(
    db: AsyncSession,
    *,
    donation_id: UUID,
    action: str,
    remarks: Optional[str] = None,
    user_id: Optional[UUID] = None,
) -> DonationScreening:
    """HITL release gate for a donation's screening.

    ``action`` = ``accept`` | ``reject``.
        accept — requires all markers non-reactive and entered; releases every
                 quarantined unit to ``available`` and completes the donation.
        reject — discards every unit and the donation.

    A reactive marker can never be accepted — the officer must reject. This is
    the blood bank's equivalent of the lab's pathologist sign-out gate.
    """
    if action not in ("accept", "reject"):
        raise ValueError("action must be 'accept' or 'reject'")

    screening = await _get_screening(db, donation_id)
    if screening.status != ScreeningStatus.entered:
        raise ValueError(
            f"Only screening awaiting review can be signed out (current: {screening.status.value})"
        )

    units = list(
        (
            await db.execute(select(BloodUnit).where(BloodUnit.donation_id == donation_id))
        ).scalars().all()
    )
    donation = await _get_donation(db, donation_id)
    now = _now()

    if action == "accept":
        if _has_pending(screening):
            raise ValueError("All TTI markers must be resulted before release")
        if _has_reactive(screening):
            raise ValueError("Cannot release a donation with a reactive TTI marker — reject it")
        screening.status = ScreeningStatus.passed
        for u in units:
            if u.status == BloodUnitStatus.quarantine:
                u.status = BloodUnitStatus.available
        donation.status = DonationStatus.completed
    else:  # reject
        screening.status = ScreeningStatus.failed
        reason = remarks or "Screening rejected"
        for u in units:
            if u.status in (BloodUnitStatus.quarantine, BloodUnitStatus.available):
                u.status = BloodUnitStatus.discarded
                u.discard_reason = reason
        donation.status = DonationStatus.discarded

    screening.reviewed_by = user_id
    screening.reviewed_at = now
    if remarks is not None:
        screening.remarks = remarks

    _audit(
        db,
        user_id=user_id,
        action=f"blood_bank.screening.{action}",
        resource_type="blood_donation_screening",
        resource_id=screening.id,
        metadata={"units": len(units), "result": screening.status.value},
    )
    await db.commit()
    log.info(
        "blood_screening_reviewed",
        donation_id=str(donation_id),
        action=action,
        units=len(units),
    )
    return screening


# ── Inventory ─────────────────────────────────────────────────────────────────


async def sweep_expired(db: AsyncSession) -> int:
    """Flip past-expiry ``available`` units to ``expired``. Returns the count.

    Called lazily before inventory reads so the board reflects expiry without a
    background job (Phase 3). Quarantined units are left untouched — they are
    handled by the screening gate.
    """
    now = _now()
    stmt = select(BloodUnit).where(
        BloodUnit.status == BloodUnitStatus.available,
        BloodUnit.expiry_date < now,
    )
    rows = list((await db.execute(stmt)).scalars().all())
    for u in rows:
        u.status = BloodUnitStatus.expired
    if rows:
        await db.commit()
        log.info("blood_units_expired_swept", n=len(rows))
    return len(rows)


def _unit_payload(unit: BloodUnit, *, now: datetime) -> dict[str, Any]:
    days = (_aware(unit.expiry_date) - now).days
    return {
        "id": unit.id,
        "unit_number": unit.unit_number,
        "donation_id": unit.donation_id,
        "component_type": unit.component_type,
        "blood_group": unit.blood_group,
        "volume_ml": unit.volume_ml,
        "collected_at": unit.collected_at,
        "expiry_date": unit.expiry_date,
        "status": unit.status,
        "storage_location": unit.storage_location,
        "days_to_expiry": days,
        "is_expiring_soon": unit.status == BloodUnitStatus.available
        and 0 <= days <= EXPIRING_SOON_DAYS,
    }


async def list_units(
    db: AsyncSession,
    *,
    hospital_id: Optional[UUID] = None,
    component_type: Optional[str] = None,
    blood_group: Optional[str] = None,
    status: Optional[str] = None,
    page: int = 1,
    size: int = 50,
) -> list[dict[str, Any]]:
    """List blood units, FEFO-ordered (nearest expiry first)."""
    await sweep_expired(db)
    stmt = select(BloodUnit)
    if hospital_id:
        stmt = stmt.where(BloodUnit.hospital_id == hospital_id)
    if component_type:
        stmt = stmt.where(BloodUnit.component_type == component_type)
    if blood_group:
        stmt = stmt.where(BloodUnit.blood_group == blood_group)
    if status:
        stmt = stmt.where(BloodUnit.status == status)
    stmt = stmt.order_by(BloodUnit.expiry_date.asc()).offset((page - 1) * size).limit(size)
    rows = list((await db.execute(stmt)).scalars().all())
    now = _now()
    return [_unit_payload(u, now=now) for u in rows]


async def discard_unit(
    db: AsyncSession,
    *,
    unit_id: UUID,
    reason: str,
    user_id: Optional[UUID] = None,
) -> dict[str, Any]:
    """Discard a single unit (wastage / damage). Issued units can't be discarded."""
    unit = (
        await db.execute(select(BloodUnit).where(BloodUnit.id == unit_id))
    ).scalar_one_or_none()
    if unit is None:
        raise LookupError("Blood unit not found")
    if unit.status in (BloodUnitStatus.issued, BloodUnitStatus.transfused):
        raise ValueError(f"Cannot discard a unit in status '{unit.status.value}'")
    unit.status = BloodUnitStatus.discarded
    unit.discard_reason = reason
    _audit(
        db,
        user_id=user_id,
        action="blood_bank.unit.discard",
        resource_type="blood_unit",
        resource_id=unit.id,
        metadata={"reason": reason},
    )
    await db.commit()
    log.info("blood_unit_discarded", unit_id=str(unit.id))
    return _unit_payload(unit, now=_now())


# ── Donation reads ────────────────────────────────────────────────────────────


async def list_donations(
    db: AsyncSession,
    *,
    hospital_id: Optional[UUID] = None,
    status: Optional[str] = None,
    screening_status: Optional[str] = None,
    page: int = 1,
    size: int = 20,
) -> list[dict[str, Any]]:
    """List donations (newest first) with donor name + screening roll-up."""
    stmt = (
        select(BloodDonation, BloodDonor.full_name)
        .join(BloodDonor, BloodDonation.donor_id == BloodDonor.id)
    )
    if hospital_id:
        stmt = stmt.where(BloodDonation.hospital_id == hospital_id)
    if status:
        stmt = stmt.where(BloodDonation.status == status)
    stmt = stmt.order_by(BloodDonation.donation_date.desc()).offset((page - 1) * size).limit(size)
    rows = (await db.execute(stmt)).all()

    out: list[dict[str, Any]] = []
    for donation, donor_name in rows:
        screening = (
            await db.execute(
                select(DonationScreening).where(DonationScreening.donation_id == donation.id)
            )
        ).scalar_one_or_none()
        if screening_status and (screening is None or screening.status.value != screening_status):
            continue
        unit_count = (
            await db.execute(
                select(func.count(BloodUnit.id)).where(BloodUnit.donation_id == donation.id)
            )
        ).scalar_one()
        out.append(
            {
                "id": donation.id,
                "donation_code": donation.donation_code,
                "donor_id": donation.donor_id,
                "donor_name": donor_name,
                "blood_group": donation.blood_group,
                "donation_type": donation.donation_type,
                "donation_date": donation.donation_date,
                "status": donation.status,
                "screening_status": screening.status if screening else None,
                "unit_count": unit_count,
            }
        )
    return out


async def get_donation_detail(db: AsyncSession, donation_id: UUID) -> dict[str, Any]:
    """Full donation view — donor info, screening, and component units."""
    donation = await _get_donation(db, donation_id)
    donor = (
        await db.execute(select(BloodDonor).where(BloodDonor.id == donation.donor_id))
    ).scalar_one_or_none()
    screening = (
        await db.execute(
            select(DonationScreening).where(DonationScreening.donation_id == donation_id)
        )
    ).scalar_one_or_none()
    units = list(
        (
            await db.execute(
                select(BloodUnit)
                .where(BloodUnit.donation_id == donation_id)
                .order_by(BloodUnit.expiry_date.asc())
            )
        ).scalars().all()
    )
    now = _now()
    return {
        "id": donation.id,
        "donation_code": donation.donation_code,
        "donor_id": donation.donor_id,
        "donor_name": donor.full_name if donor else None,
        "donor_code": donor.donor_code if donor else None,
        "hospital_id": donation.hospital_id,
        "donation_type": donation.donation_type,
        "donation_date": donation.donation_date,
        "bag_number": donation.bag_number,
        "blood_group": donation.blood_group,
        "volume_ml": donation.volume_ml,
        "hemoglobin": donation.hemoglobin,
        "bp_systolic": donation.bp_systolic,
        "bp_diastolic": donation.bp_diastolic,
        "pulse": donation.pulse,
        "weight_kg": donation.weight_kg,
        "temperature_c": donation.temperature_c,
        "status": donation.status,
        "camp_name": donation.camp_name,
        "notes": donation.notes,
        "created_at": donation.created_at,
        "screening": screening,
        "units": [_unit_payload(u, now=now) for u in units],
    }


# ── Metrics ───────────────────────────────────────────────────────────────────


async def get_metrics(
    db: AsyncSession, *, hospital_id: Optional[UUID] = None
) -> dict[str, Any]:
    """KPI roll-up + stock grid for the blood-bank dashboard."""
    await sweep_expired(db)
    now = _now()

    def _scope(stmt: Any, model: Any) -> Any:
        return stmt.where(model.hospital_id == hospital_id) if hospital_id else stmt

    total_donors = (await db.execute(select(func.count(BloodDonor.id)))).scalar_one()
    active_donors = (
        await db.execute(
            select(func.count(BloodDonor.id)).where(BloodDonor.status == DonorStatus.active)
        )
    ).scalar_one()

    async def _count_units(status: BloodUnitStatus) -> int:
        return (
            await db.execute(
                _scope(
                    select(func.count(BloodUnit.id)).where(BloodUnit.status == status),
                    BloodUnit,
                )
            )
        ).scalar_one()

    available = await _count_units(BloodUnitStatus.available)
    quarantine = await _count_units(BloodUnitStatus.quarantine)
    reserved = await _count_units(BloodUnitStatus.reserved)
    expired = await _count_units(BloodUnitStatus.expired)

    expiring_soon = (
        await db.execute(
            _scope(
                select(func.count(BloodUnit.id)).where(
                    BloodUnit.status == BloodUnitStatus.available,
                    BloodUnit.expiry_date >= now,
                    BloodUnit.expiry_date <= now + timedelta(days=EXPIRING_SOON_DAYS),
                ),
                BloodUnit,
            )
        )
    ).scalar_one()

    pending_screening = (
        await db.execute(
            select(func.count(DonationScreening.id)).where(
                DonationScreening.status.in_(
                    [ScreeningStatus.pending, ScreeningStatus.entered]
                )
            )
        )
    ).scalar_one()

    start_of_day = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    donations_today = (
        await db.execute(
            _scope(
                select(func.count(BloodDonation.id)).where(
                    BloodDonation.donation_date >= start_of_day
                ),
                BloodDonation,
            )
        )
    ).scalar_one()

    # Phase 2 — clinical requests not yet fulfilled or cancelled.
    open_requests = (
        await db.execute(
            _scope(
                select(func.count(BloodRequest.id)).where(
                    BloodRequest.status.notin_(
                        [BloodRequestStatus.fulfilled, BloodRequestStatus.cancelled]
                    )
                ),
                BloodRequest,
            )
        )
    ).scalar_one()

    # Available stock grid (component × group) + by-group totals.
    grid_stmt = _scope(
        select(
            BloodUnit.component_type,
            BloodUnit.blood_group,
            func.count(BloodUnit.id),
        ).where(BloodUnit.status == BloodUnitStatus.available),
        BloodUnit,
    ).group_by(BloodUnit.component_type, BloodUnit.blood_group)
    grid_rows = (await db.execute(grid_stmt)).all()

    stock_grid = [
        {"component_type": comp, "blood_group": grp, "available": count}
        for comp, grp, count in grid_rows
    ]
    by_group: dict[str, int] = {}
    for _comp, grp, count in grid_rows:
        key = grp.value if hasattr(grp, "value") else str(grp)
        by_group[key] = by_group.get(key, 0) + count

    return {
        "total_donors": total_donors,
        "active_donors": active_donors,
        "available_units": available,
        "quarantine_units": quarantine,
        "reserved_units": reserved,
        "expiring_soon": expiring_soon,
        "expired_units": expired,
        "pending_screening": pending_screening,
        "donations_today": donations_today,
        "open_requests": open_requests,
        "by_group": by_group,
        "stock_grid": stock_grid,
    }


# ── Internal helpers ──────────────────────────────────────────────────────────


async def _get_donation(db: AsyncSession, donation_id: UUID) -> BloodDonation:
    donation = (
        await db.execute(select(BloodDonation).where(BloodDonation.id == donation_id))
    ).scalar_one_or_none()
    if donation is None:
        raise LookupError("Donation not found")
    return donation


async def _get_screening(db: AsyncSession, donation_id: UUID) -> DonationScreening:
    screening = (
        await db.execute(
            select(DonationScreening).where(DonationScreening.donation_id == donation_id)
        )
    ).scalar_one_or_none()
    if screening is None:
        raise LookupError("Screening record not found")
    return screening


def _has_reactive(s: DonationScreening) -> bool:
    return any(getattr(s, m) == ScreeningResult.reactive for m in _TTI_MARKERS)


def _has_pending(s: DonationScreening) -> bool:
    return any(getattr(s, m) == ScreeningResult.pending for m in _TTI_MARKERS)
