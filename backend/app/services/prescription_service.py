"""Prescription service — digital prescription lifecycle with pharmacy fulfillment."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.patient import Patient
from app.models.prescription import (
    FulfillmentStatus,
    Prescription,
    PrescriptionFulfillment,
    PrescriptionItem,
    PrescriptionStatus,
    RefillRequest,
    RefillStatus,
)

log = structlog.get_logger()


async def get_prescriptions(
    patient_id: UUID,
    db: AsyncSession,
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> list[dict[str, Any]]:
    q = (
        select(
            Prescription,
            Doctor,
            Hospital,
            func.count(PrescriptionItem.id).label("item_count"),
        )
        .outerjoin(Doctor, Prescription.doctor_id == Doctor.id)
        .outerjoin(Hospital, Prescription.hospital_id == Hospital.id)
        .outerjoin(PrescriptionItem, PrescriptionItem.prescription_id == Prescription.id)
        .where(Prescription.patient_id == patient_id)
        .group_by(Prescription.id, Doctor.id, Hospital.id)
    )
    if status:
        q = q.where(Prescription.status == status)
    q = q.order_by(Prescription.prescribed_at.desc()).offset((page - 1) * size).limit(size)

    rows = (await db.execute(q)).all()
    result = []
    for r in rows:
        fulfillment = (
            await db.execute(
                select(PrescriptionFulfillment)
                .where(PrescriptionFulfillment.prescription_id == r.Prescription.id)
                .order_by(PrescriptionFulfillment.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        result.append({
            "id": r.Prescription.id,
            "status": r.Prescription.status.value,
            "prescribed_at": r.Prescription.prescribed_at,
            "valid_until": r.Prescription.valid_until,
            "refills_remaining": r.Prescription.refills_remaining,
            "doctor_name": r.Doctor.full_name if r.Doctor else None,
            "hospital_name": r.Hospital.name_en if r.Hospital else None,
            "item_count": r.item_count,
            "fulfillment_status": fulfillment.status.value if fulfillment else None,
            "notes": r.Prescription.notes,
        })
    return result


async def get_prescription_detail(
    prescription_id: UUID, db: AsyncSession
) -> dict[str, Any] | None:
    rx = (
        await db.execute(
            select(Prescription)
            .options(
                selectinload(Prescription.items),
                selectinload(Prescription.fulfillments),
                selectinload(Prescription.refill_requests),
            )
            .where(Prescription.id == prescription_id)
        )
    ).scalar_one_or_none()

    if not rx:
        return None

    doctor = None
    if rx.doctor_id:
        doctor = (
            await db.execute(select(Doctor).where(Doctor.id == rx.doctor_id))
        ).scalar_one_or_none()

    hospital = None
    if rx.hospital_id:
        hospital = (
            await db.execute(select(Hospital).where(Hospital.id == rx.hospital_id))
        ).scalar_one_or_none()

    return {
        "id": rx.id,
        "patient_id": rx.patient_id,
        "status": rx.status.value,
        "prescribed_at": rx.prescribed_at,
        "valid_until": rx.valid_until,
        "refills_remaining": rx.refills_remaining,
        "doctor_name": doctor.full_name if doctor else None,
        "hospital_name": hospital.name_en if hospital else None,
        "notes": rx.notes,
        "items": [
            {
                "id": item.id,
                "drug_name": item.drug_name,
                "generic_name": item.generic_name,
                "dosage": item.dosage,
                "frequency": item.frequency,
                "duration_days": item.duration_days,
                "route": item.route,
                "with_food": item.with_food,
                "instructions_en": item.instructions_en,
                "instructions_hi": item.instructions_hi,
            }
            for item in rx.items
        ],
        "fulfillments": [
            {
                "id": f.id,
                "status": f.status.value,
                "dispensed_at": f.dispensed_at,
                "collected_at": f.collected_at,
            }
            for f in rx.fulfillments
        ],
        "refill_requests": [
            {
                "id": rr.id,
                "status": rr.status.value,
                "requested_at": rr.requested_at,
                "reviewed_at": rr.reviewed_at,
                "rejection_reason": rr.rejection_reason,
            }
            for rr in rx.refill_requests
        ],
    }


async def request_refill(
    prescription_id: UUID, patient_id: UUID, db: AsyncSession
) -> RefillRequest | None:
    rx = (
        await db.execute(
            select(Prescription).where(Prescription.id == prescription_id)
        )
    ).scalar_one_or_none()

    if not rx or rx.patient_id != patient_id:
        return None
    if rx.refills_remaining <= 0:
        return None

    refill = RefillRequest(
        prescription_id=prescription_id,
        patient_id=patient_id,
        status=RefillStatus.pending,
        requested_at=datetime.now(timezone.utc),
    )
    db.add(refill)
    await db.commit()
    await db.refresh(refill)
    return refill


async def get_pharmacy_queue(
    db: AsyncSession,
    hospital_id: UUID | None = None,
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> list[dict[str, Any]]:
    q = (
        select(PrescriptionFulfillment, Prescription, Doctor, Patient)
        .join(Prescription, PrescriptionFulfillment.prescription_id == Prescription.id)
        .outerjoin(Doctor, Prescription.doctor_id == Doctor.id)
        .outerjoin(Patient, Prescription.patient_id == Patient.id)
    )
    if hospital_id:
        q = q.where(PrescriptionFulfillment.hospital_id == hospital_id)
    if status:
        q = q.where(PrescriptionFulfillment.status == status)
    q = q.order_by(PrescriptionFulfillment.created_at.desc()).offset((page - 1) * size).limit(size)

    rows = (await db.execute(q)).all()
    return [
        {
            "id": r.PrescriptionFulfillment.id,
            "prescription_id": r.Prescription.id,
            "patient_id": r.Prescription.patient_id,
            "patient_name": r.Patient.full_name if r.Patient else None,
            "status": r.PrescriptionFulfillment.status.value,
            "dispensed_at": r.PrescriptionFulfillment.dispensed_at,
            "collected_at": r.PrescriptionFulfillment.collected_at,
            "doctor_name": r.Doctor.full_name if r.Doctor else None,
            "prescribed_at": r.Prescription.prescribed_at,
        }
        for r in rows
    ]


async def update_fulfillment_status(
    fulfillment_id: UUID, new_status: str, db: AsyncSession
) -> bool:
    fulfillment = (
        await db.execute(
            select(PrescriptionFulfillment)
            .where(PrescriptionFulfillment.id == fulfillment_id)
        )
    ).scalar_one_or_none()

    if not fulfillment:
        return False

    fulfillment.status = FulfillmentStatus(new_status)
    now = datetime.now(timezone.utc)
    if new_status == FulfillmentStatus.dispensing.value:
        fulfillment.dispensed_at = now
    elif new_status == FulfillmentStatus.collected.value:
        fulfillment.collected_at = now
    await db.commit()
    return True
