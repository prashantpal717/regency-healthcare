"""Doctor listing and availability service.

Handles doctor directory queries (filter by specialty, hospital, city,
name) and time-slot lookups for the appointment booking flow.

- ``list_doctors()`` — paginated list with optional filters, joins
  specialty + hospital for display data.
- ``get_doctor()`` — single profile.
- ``get_availability()`` — all future un-booked slots.
- ``get_slots_for_date()`` — slots for a specific date.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.slot import Slot
from app.models.specialty import Specialty


def _doctor_row_to_dict(doc: Doctor, spec: Specialty, hosp: Hospital) -> dict[str, Any]:
    return {
        "id": doc.id,
        "full_name": doc.full_name,
        "qualification": doc.qualification,
        "experience_years": doc.experience_years,
        "photo_initials": doc.photo_initials,
        "consultation_fee_inr": doc.consultation_fee_inr,
        "rating": doc.rating,
        "total_reviews": doc.total_reviews,
        "is_active": doc.is_active,
        "specialty_id": doc.specialty_id,
        "specialty_name_en": spec.name_en,
        "specialty_name_hi": spec.name_hi,
        "specialty_slug": spec.slug,
        "hospital_id": doc.hospital_id,
        "hospital_name_en": hosp.name_en,
        "hospital_city": hosp.city,
        "available_days": doc.available_days,
        "languages": doc.languages,
        "bio_en": doc.bio_en,
        "bio_hi": doc.bio_hi,
        "registration_number": doc.registration_number,
    }


def _apply_doctor_filters(q, specialty, hospital, city, name):
    """Shared WHERE-clause builder used by both ``list_doctors`` and
    ``count_doctors`` so the filtered result count always matches the
    paginated rows the client sees.
    """
    q = q.where(Doctor.is_active.is_(True))
    if specialty:
        # The frontend sends the human-readable English name (e.g.
        # "Cardiology") because the dropdown options use the display label
        # as their value. Older internal callers may still pass the slug
        # ("cardiology"). Accept either by OR-ing on slug AND a
        # case-insensitive name match — costs one extra index lookup but
        # makes the API forgiving for both UI and admin scripts.
        q = q.where(
            (Specialty.slug == specialty) | (Specialty.name_en.ilike(specialty))
        )
    if hospital:
        q = q.where(Hospital.slug == hospital)
    if city:
        q = q.where(Hospital.city.ilike(f"%{city}%"))
    if name:
        q = q.where(Doctor.full_name.ilike(f"%{name}%"))
    return q


# Supported sort orders. Kept as a small lookup so the router can validate
# the query param without re-defining magic strings, and so adding new modes
# (e.g. "experience") later is a one-line change.
_SORT_CLAUSES = {
    "name": Doctor.full_name.asc(),
    "rating": Doctor.rating.desc(),
    "experience": Doctor.experience_years.desc(),
}


async def list_doctors(
    db: AsyncSession,
    specialty: str | None = None,
    hospital: str | None = None,
    city: str | None = None,
    name: str | None = None,
    page: int = 1,
    size: int = 1000,
    sort: str = "name",
) -> list[dict[str, Any]]:
    q = (
        select(Doctor, Specialty, Hospital)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .join(Hospital, Doctor.hospital_id == Hospital.id)
    )
    q = _apply_doctor_filters(q, specialty, hospital, city, name)
    # Default ordering is alphabetical (full_name asc) so the directory grid
    # paginates predictably — "Dr. Abhijeet…" on page 1, "Dr. Vikram…" on the
    # last page. Older callers can opt back into rating sort via ?sort=rating.
    order_clause = _SORT_CLAUSES.get(sort, _SORT_CLAUSES["name"])
    q = q.order_by(order_clause).offset((page - 1) * size).limit(size)

    rows = (await db.execute(q)).all()
    return [_doctor_row_to_dict(r.Doctor, r.Specialty, r.Hospital) for r in rows]


async def count_doctors(
    db: AsyncSession,
    specialty: str | None = None,
    hospital: str | None = None,
    city: str | None = None,
    name: str | None = None,
) -> int:
    """Return the total number of doctors matching the same filters as
    ``list_doctors`` (no pagination). The router exposes this through the
    ``X-Total-Count`` response header so the frontend can render an
    accurate page count next to the directory grid.
    """
    q = (
        select(func.count(Doctor.id))
        .select_from(Doctor)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .join(Hospital, Doctor.hospital_id == Hospital.id)
    )
    q = _apply_doctor_filters(q, specialty, hospital, city, name)
    return int((await db.execute(q)).scalar() or 0)


async def get_doctor(doctor_id: UUID, db: AsyncSession) -> dict[str, Any] | None:
    row = (
        await db.execute(
            select(Doctor, Specialty, Hospital)
            .join(Specialty, Doctor.specialty_id == Specialty.id)
            .join(Hospital, Doctor.hospital_id == Hospital.id)
            .where(Doctor.id == doctor_id)
        )
    ).one_or_none()
    if not row:
        return None
    return _doctor_row_to_dict(row.Doctor, row.Specialty, row.Hospital)


async def get_availability(doctor_id: UUID, db: AsyncSession) -> list[Slot]:
    today = date.today()
    end_date = today + timedelta(days=14)
    return list(
        (
            await db.execute(
                select(Slot)
                .where(
                    Slot.doctor_id == doctor_id,
                    Slot.date >= today,
                    Slot.date <= end_date,
                    Slot.is_booked.is_(False),
                )
                .order_by(Slot.date, Slot.start_time)
            )
        ).scalars().all()
    )


async def get_slots_for_date(
    doctor_id: UUID, slot_date: date, db: AsyncSession
) -> list[Slot]:
    return list(
        (
            await db.execute(
                select(Slot)
                .where(Slot.doctor_id == doctor_id, Slot.date == slot_date)
                .order_by(Slot.start_time)
            )
        ).scalars().all()
    )


async def get_doctor_queue(
    doctor_id: UUID, target_date: date, db: AsyncSession
) -> list[dict[str, Any]]:
    """Return the doctor's appointments for a single day as dicts.

    Shape matches :class:`AppointmentSummary` (denormalised joins to
    Doctor / Specialty / Hospital) so the router can ``model_validate``
    each row without a second query pass. Cancelled appointments are
    excluded; both ``confirmed`` and ``completed`` rows are included so
    the morning queue and the day's history live in one list.
    """
    from app.models.appointment import Appointment, AppointmentStatus
    from app.models.hospital import Hospital
    from app.models.specialty import Specialty

    rows = (
        await db.execute(
            select(Appointment, Doctor, Specialty, Hospital)
            .join(Doctor, Appointment.doctor_id == Doctor.id)
            .join(Specialty, Doctor.specialty_id == Specialty.id)
            .join(Hospital, Appointment.hospital_id == Hospital.id)
            .where(
                Appointment.doctor_id == doctor_id,
                Appointment.appointment_date == target_date,
                Appointment.status != AppointmentStatus.cancelled,
            )
            .order_by(Appointment.appointment_time)
        )
    ).all()

    return [
        {
            "id": r.Appointment.id,
            "doctor_id": r.Appointment.doctor_id,
            "doctor_name": r.Doctor.full_name,
            "specialty_name_en": r.Specialty.name_en,
            "hospital_name_en": r.Hospital.name_en,
            "type": r.Appointment.type.value,
            "status": r.Appointment.status.value,
            "appointment_date": r.Appointment.appointment_date,
            "appointment_time": r.Appointment.appointment_time,
            "chief_complaint": r.Appointment.chief_complaint,
        }
        for r in rows
    ]
