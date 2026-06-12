"""Blood Bank — donation camps / blood drives (Phase 3b).

Vendor-agnostic CRUD + stats for blood-donation camps. Donations attribute to a
camp via ``BloodDonation.camp_id`` (set at collection time); camp stats
(donations, distinct donors, units collected) are aggregated here from the
linked rows — nothing is denormalised on the camp.

No FastAPI imports. Mutations append append-only ``audit_logs`` rows.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.blood_bank import (
    BloodCamp,
    BloodDonation,
    BloodUnit,
    CampStatus,
)

log = structlog.get_logger()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _audit(
    db: AsyncSession,
    *,
    user_id: Optional[UUID],
    action: str,
    resource_id: UUID,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user_id,
            action=action,
            resource_type="blood_camp",
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


async def _next_code(db: AsyncSession) -> str:
    count = (await db.execute(select(func.count(BloodCamp.id)))).scalar_one()
    return f"CAMP-{count + 1:06d}"


async def _camp_stats(db: AsyncSession, camp_id: UUID) -> dict[str, int]:
    """Aggregate donations / distinct donors / units collected for a camp."""
    donations = (
        await db.execute(
            select(func.count(BloodDonation.id)).where(BloodDonation.camp_id == camp_id)
        )
    ).scalar_one()
    donors = (
        await db.execute(
            select(func.count(func.distinct(BloodDonation.donor_id))).where(
                BloodDonation.camp_id == camp_id
            )
        )
    ).scalar_one()
    units = (
        await db.execute(
            select(func.count(BloodUnit.id))
            .select_from(BloodDonation)
            .join(BloodUnit, BloodUnit.donation_id == BloodDonation.id)
            .where(BloodDonation.camp_id == camp_id)
        )
    ).scalar_one()
    return {"donations": donations, "donors": donors, "units_collected": units}


def _camp_payload(camp: BloodCamp, stats: dict[str, int]) -> dict[str, Any]:
    return {
        "id": camp.id,
        "camp_code": camp.camp_code,
        "name": camp.name,
        "hospital_id": camp.hospital_id,
        "location": camp.location,
        "organizer": camp.organizer,
        "scheduled_date": camp.scheduled_date,
        "target_units": camp.target_units,
        "status": camp.status,
        "notes": camp.notes,
        "created_at": camp.created_at,
        **stats,
    }


async def create_camp(
    db: AsyncSession, *, data: dict[str, Any], user_id: Optional[UUID] = None
) -> BloodCamp:
    """Schedule a new blood-donation camp."""
    camp = BloodCamp(
        camp_code=await _next_code(db),
        name=data["name"],
        hospital_id=data.get("hospital_id"),
        location=data.get("location"),
        organizer=data.get("organizer"),
        scheduled_date=data["scheduled_date"],
        target_units=data.get("target_units"),
        status=CampStatus.planned,
        notes=data.get("notes"),
        created_by=user_id,
    )
    db.add(camp)
    await db.flush()
    _audit(db, user_id=user_id, action="blood_bank.camp.create", resource_id=camp.id,
           metadata={"camp_code": camp.camp_code})
    await db.commit()
    log.info("blood_camp_created", camp_id=str(camp.id))
    return camp


async def list_camps(
    db: AsyncSession,
    *,
    hospital_id: Optional[UUID] = None,
    status: Optional[str] = None,
    page: int = 1,
    size: int = 50,
) -> list[dict[str, Any]]:
    """List camps (soonest scheduled first) with aggregated stats."""
    stmt = select(BloodCamp)
    if hospital_id:
        stmt = stmt.where(BloodCamp.hospital_id == hospital_id)
    if status:
        stmt = stmt.where(BloodCamp.status == status)
    stmt = stmt.order_by(BloodCamp.scheduled_date.desc()).offset((page - 1) * size).limit(size)
    camps = list((await db.execute(stmt)).scalars().all())
    out = []
    for camp in camps:
        out.append(_camp_payload(camp, await _camp_stats(db, camp.id)))
    return out


async def get_camp(db: AsyncSession, camp_id: UUID) -> dict[str, Any]:
    camp = (
        await db.execute(select(BloodCamp).where(BloodCamp.id == camp_id))
    ).scalar_one_or_none()
    if camp is None:
        raise LookupError("Camp not found")
    return _camp_payload(camp, await _camp_stats(db, camp.id))


async def update_camp_status(
    db: AsyncSession, *, camp_id: UUID, status: str, user_id: Optional[UUID] = None
) -> dict[str, Any]:
    """Transition a camp to ``planned`` | ``active`` | ``completed`` | ``cancelled``."""
    try:
        new_status = CampStatus(status)
    except ValueError as exc:
        raise ValueError("Invalid camp status") from exc
    camp = (
        await db.execute(select(BloodCamp).where(BloodCamp.id == camp_id))
    ).scalar_one_or_none()
    if camp is None:
        raise LookupError("Camp not found")
    camp.status = new_status
    _audit(db, user_id=user_id, action="blood_bank.camp.status", resource_id=camp.id,
           metadata={"status": new_status.value})
    await db.commit()
    return _camp_payload(camp, await _camp_stats(db, camp.id))
