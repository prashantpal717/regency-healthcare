"""Idempotent backfill — IPD portal Phase 4 data-migration rehearsal.

docs/ipd-portal-design.md §8 item 2 ("Data migration rehearsal"). Three
independent repairs, safe to re-run, each skipping rows that already have
the field populated:

  1. Bed.bed_class — assign a default class to any bed missing one,
     derived from its ward's clinical type (an ICU ward's beds -> icu
     class, a Private ward's beds -> private class, everything else ->
     general) since BedClass has no maternity/pediatric member of its
     own (D1's reference bed map bills those wards at general rates
     unless a hospital's finance team overrides per-bed).
  2. bed_assignments — open a ledger row for any `admitted` Admission
     that has a bed but no open BedAssignment (e.g. rows created before
     G2 landed, or via a path that bypassed ipd_service.create_admission).
     Snapshots the bed's (now-backfilled) class + resolved tariff, same
     as a live admit, so the room-rent accrual job (G7) can pick it up.
  3. Admission.admission_no — generate one for any `admitted` admission
     missing it, sequenced per hospital by the admission's own
     admitted_at year (not today's year, so a historical admission gets
     a number consistent with when it actually happened), seeded from
     whatever's already assigned so a re-run never collides.

Run:
    docker compose exec backend python backfill_ipd_phase4_rehearsal.py
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.models.ipd import (
    Admission,
    AdmissionStatus,
    Bed,
    BedAssignment,
    BedClass,
    BedClassTariff,
    Ward,
    WardType,
)

_WARD_TYPE_TO_BED_CLASS: dict[WardType, BedClass] = {
    WardType.icu: BedClass.icu,
    WardType.private: BedClass.private,
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _backfill_bed_classes(db: AsyncSession) -> int:
    rows = (
        await db.execute(
            select(Bed, Ward).join(Ward, Bed.ward_id == Ward.id).where(Bed.bed_class.is_(None))
        )
    ).all()
    for bed, ward in rows:
        bed.bed_class = _WARD_TYPE_TO_BED_CLASS.get(ward.ward_type, BedClass.general)
    return len(rows)


async def _resolve_tariff(
    db: AsyncSession, hospital_id: UUID | None, bed_class: BedClass
) -> UUID | None:
    if hospital_id is None:
        return None
    row = (
        await db.execute(
            select(BedClassTariff).where(
                BedClassTariff.hospital_id == hospital_id, BedClassTariff.bed_class == bed_class
            )
        )
    ).scalar_one_or_none()
    return row.tariff_id if row else None


async def _backfill_bed_assignments(db: AsyncSession) -> int:
    admissions = (
        await db.execute(
            select(Admission).where(
                Admission.status == AdmissionStatus.admitted, Admission.bed_id.isnot(None)
            )
        )
    ).scalars().all()

    n = 0
    for adm in admissions:
        has_open = await db.scalar(
            select(func.count(BedAssignment.id)).where(
                BedAssignment.admission_id == adm.id, BedAssignment.released_at.is_(None)
            )
        )
        if has_open:
            continue
        bed = await db.get(Bed, adm.bed_id)
        if bed is None:
            continue
        tariff_id = (
            await _resolve_tariff(db, adm.hospital_id, bed.bed_class) if bed.bed_class else None
        )
        db.add(
            BedAssignment(
                admission_id=adm.id,
                bed_id=bed.id,
                bed_class=bed.bed_class,
                tariff_item_id=tariff_id,
                assigned_at=adm.admitted_at or _now(),
                reason="phase4_backfill",
            )
        )
        n += 1
    return n


async def _backfill_admission_numbers(db: AsyncSession) -> int:
    admissions = (
        await db.execute(
            select(Admission)
            .where(
                Admission.status == AdmissionStatus.admitted,
                Admission.admission_no.is_(None),
                Admission.hospital_id.isnot(None),
            )
            .order_by(Admission.admitted_at.asc())
        )
    ).scalars().all()

    seq: dict[tuple[UUID | None, str], int] = {}
    for adm in admissions:
        year = (adm.admitted_at or _now()).strftime("%y")
        key = (adm.hospital_id, year)
        if key not in seq:
            prefix = f"RGY-IPD-{year}-"
            seq[key] = (
                await db.scalar(
                    select(func.count(Admission.id)).where(
                        Admission.hospital_id == adm.hospital_id,
                        Admission.admission_no.like(f"{prefix}%"),
                    )
                )
                or 0
            )
        seq[key] += 1
        adm.admission_no = f"RGY-IPD-{year}-{seq[key]:05d}"
    return len(admissions)


async def rehearse(db: AsyncSession) -> None:
    # Order matters: bed classes must be backfilled before bed_assignments
    # so the new ledger rows snapshot a real class (and can resolve a
    # tariff), not None.
    n_classes = await _backfill_bed_classes(db)
    n_assignments = await _backfill_bed_assignments(db)
    n_numbers = await _backfill_admission_numbers(db)
    await db.commit()
    print(
        f"✓ Phase 4 rehearsal complete: {n_classes} bed classes assigned, "
        f"{n_assignments} bed_assignments opened, {n_numbers} admission numbers generated."
    )


async def main() -> None:
    async with AsyncSessionLocal() as db:
        await rehearse(db)


if __name__ == "__main__":
    asyncio.run(main())
