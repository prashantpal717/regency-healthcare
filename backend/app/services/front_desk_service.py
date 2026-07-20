"""Front Desk (Reception) Portal service (M19.10).

Reception-facing aggregates + patient registration/search. Reuses the
existing booking/identity infrastructure; this module only adds the
desk-specific reads + the staff (no-OTP) registration path.

Conventions: raises plain domain errors (router maps to HTTP); never
imports FastAPI.
"""

from __future__ import annotations

from datetime import date as date_cls
from datetime import datetime, timezone
from uuid import UUID

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment, AppointmentStatus
from app.models.billing_account import ChargeSource
from app.models.doctor import Doctor
from app.models.invoice import (
    Invoice,
    InvoiceLineItem,
    InvoiceStatus,
    LineItemCategory,
    Payment,
    PaymentMethod,
)
from app.models.opd_session import OpdSession
from app.models.patient import Gender, Patient
from app.models.user import User, UserRole
from app.services.billing import account_service
from app.services.demo_profile_guard import assert_mobile_not_protected

log = structlog.get_logger()

# Live statuses (a held appointment that still counts toward the day).
_ACTIVE = (
    AppointmentStatus.confirmed,
    AppointmentStatus.waiting,
    AppointmentStatus.in_consultation,
)


def _compute_age(dob: date_cls | None) -> int | None:
    if dob is None:
        return None
    today = date_cls.today()
    return max(0, today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day)))


# ── Dashboard ────────────────────────────────────────────────────────


async def today_overview(hospital_id: UUID | None, db: AsyncSession) -> dict:
    """Reception's "today at a glance" for one hospital (or all if None).

    Counts today's appointments by state + a per-doctor strip. ``expected_fee``
    sums the consultation fee over active (not cancelled/no-show) appts.
    """
    today = date_cls.today()

    doc_filter = []
    if hospital_id is not None:
        doc_filter.append(Doctor.hospital_id == hospital_id)

    # All today's appointments for the in-scope doctors, joined to doctor
    # (for fee + name) — one query.
    rows = (
        await db.execute(
            select(Appointment, Doctor)
            .join(Doctor, Appointment.doctor_id == Doctor.id)
            .where(Appointment.appointment_date == today, *doc_filter)
        )
    ).all()

    counts = {
        "appointments": 0, "checked_in": 0, "waiting": 0,
        "completed": 0, "walk_ins": 0, "no_shows": 0, "expected_fee": 0,
    }
    per_doc: dict[UUID, dict] = {}
    for appt, doc in rows:
        counts["appointments"] += 1
        if appt.checked_in_at is not None:
            counts["checked_in"] += 1
        if appt.status == AppointmentStatus.waiting:
            counts["waiting"] += 1
        elif appt.status == AppointmentStatus.completed:
            counts["completed"] += 1
        elif appt.status == AppointmentStatus.no_show:
            counts["no_shows"] += 1
        if appt.is_walk_in:
            counts["walk_ins"] += 1
        if appt.status in _ACTIVE:
            counts["expected_fee"] += int(doc.consultation_fee_inr or 0)

        d = per_doc.setdefault(doc.id, {
            "doctor_id": str(doc.id), "doctor_name": doc.full_name,
            "waiting": 0, "checked_in": 0, "completed": 0, "next_token": None,
        })
        if appt.status == AppointmentStatus.waiting:
            d["waiting"] += 1
        elif appt.status == AppointmentStatus.completed:
            d["completed"] += 1
        if appt.checked_in_at is not None:
            d["checked_in"] += 1

    # current_serving_token per doctor's today session → "next_token" hint.
    sessions = (
        await db.execute(
            select(OpdSession).where(OpdSession.session_date == today)
        )
    ).scalars().all()
    for s in sessions:
        if s.doctor_id in per_doc:
            per_doc[s.doctor_id]["next_token"] = s.current_serving_token

    return {
        "date": today.isoformat(),
        "counts": counts,
        "by_doctor": sorted(per_doc.values(), key=lambda x: x["doctor_name"]),
    }


# ── Patient register / search ────────────────────────────────────────


async def roster_by_phone(phone: str, db: AsyncSession) -> list[dict]:
    """Patients registered under a phone (self + family), oldest first."""
    user = (
        await db.execute(select(User).where(User.mobile == phone.strip()))
    ).scalar_one_or_none()
    if user is None:
        return []
    patients = (
        await db.execute(
            select(Patient).where(Patient.user_id == user.id).order_by(Patient.created_at.asc())
        )
    ).scalars().all()
    return [
        {
            "id": str(p.id), "name": p.full_name, "phone": phone.strip(),
            "age": _compute_age(p.date_of_birth),
            "gender": p.gender.value if p.gender else None,
        }
        for p in patients
    ]


async def search_patients(q: str, db: AsyncSession) -> list[dict]:
    """Search patients by name or phone (ilike), newest first, capped at 20."""
    term = q.strip()
    if len(term) < 2:
        return []
    pattern = f"%{term}%"
    rows = (
        await db.execute(
            select(Patient, User)
            .outerjoin(User, Patient.user_id == User.id)
            .where(or_(Patient.full_name.ilike(pattern), User.mobile.ilike(pattern)))
            .order_by(Patient.created_at.desc())
            .limit(20)
        )
    ).all()
    return [
        {
            "id": str(p.id), "name": p.full_name,
            "phone": (u.mobile if u else None),
            "age": _compute_age(p.date_of_birth),
            "gender": p.gender.value if p.gender else None,
        }
        for p, u in rows
    ]


async def register_patient(
    phone: str, name: str, dob: date_cls | None, gender: str | None, db: AsyncSession
) -> dict:
    """Staff-side registration (no OTP — reception is trusted + patient present).

    Find-or-create the ``User`` by phone, then create a claimable ``Patient``
    profile (name + DOB + optional gender). Raises ``ValueError`` on bad input.
    """
    phone = (phone or "").strip()
    name = (name or "").strip()
    if len(phone) < 10:
        raise ValueError("A valid 10-digit mobile number is required.")
    if len(name) < 2:
        raise ValueError("Patient name is required.")

    gender_enum: Gender | None = None
    if gender:
        try:
            gender_enum = Gender(gender)
        except ValueError as exc:
            raise ValueError("Invalid gender.") from exc

    user = (
        await db.execute(select(User).where(User.mobile == phone))
    ).scalar_one_or_none()
    if user is None:
        assert_mobile_not_protected(phone)
        user = User(mobile=phone, role=UserRole.patient, is_active=True)
        db.add(user)
        await db.flush()

    patient = Patient(
        user_id=user.id, full_name=name, date_of_birth=dob,
        gender=gender_enum, ai_health_score=75, ai_score_delta=0,
    )
    db.add(patient)
    await db.commit()
    await db.refresh(patient)
    log.info("front_desk_patient_registered", patient_id=str(patient.id))
    return {
        "id": str(patient.id), "name": patient.full_name, "phone": phone,
        "age": _compute_age(patient.date_of_birth),
        "gender": patient.gender.value if patient.gender else None,
    }


# ── Booking & Walk-in ────────────────────────────────────────────────


async def book_opd(
    db: AsyncSession,
    session_id: UUID,
    *,
    patient_id: UUID | None = None,
    patient_name: str | None = None,
    patient_phone: str | None = None,
    chief_complaint: str | None = None,
    is_walk_in: bool = False,
) -> dict:
    """Issue an OPD token at the desk (no OTP — reception is trusted).

    Delegates to :func:`opd_booking_service.book_opd_token`, which already
    resolves an existing patient or a find-or-create guest and honours
    ``is_walk_in`` (capacity + guard bypass with an ``overlap_warning``).
    """
    from app.services import opd_booking_service

    return await opd_booking_service.book_opd_token(
        db,
        session_id,
        patient_id=patient_id,
        patient_name=patient_name,
        patient_phone=patient_phone,
        chief_complaint=chief_complaint,
        is_walk_in=is_walk_in,
    )


async def book_slot(
    db: AsyncSession,
    slot_id: UUID,
    *,
    patient_id: UUID | None = None,
    patient_name: str | None = None,
    patient_phone: str | None = None,
    chief_complaint: str | None = None,
    is_walk_in: bool = False,
) -> dict:
    """Book a Teleconsult **slot** at the desk.

    Resolves the patient (existing id or find-or-create guest, reusing the
    OPD resolver — no OTP), then delegates to
    :func:`appointment_service.book_appointment` with the reception override
    flag. Returns ``{"appointment": <detail dict>, "overlap_warning": bool}``.
    """
    from app.models.slot import Slot
    from app.services import appointment_service, opd_booking_service

    patient = await opd_booking_service._resolve_patient(
        db, patient_id, patient_name, patient_phone
    )
    slot = (
        await db.execute(select(Slot).where(Slot.id == slot_id))
    ).scalar_one_or_none()
    if slot is None:
        raise LookupError("Slot not found")

    appt = await appointment_service.book_appointment(
        patient_id=patient.id,
        doctor_id=slot.doctor_id,
        slot_id=slot_id,
        chief_complaint=chief_complaint,
        appt_type="teleconsult",
        db=db,
        is_walk_in=is_walk_in,
    )
    return {"appointment": appt, "overlap_warning": appt.get("overlap_warning", False)}


# ── Check-in ─────────────────────────────────────────────────────────


def _checkin_row(appt: Appointment, patient_name: str, doctor_name: str) -> dict:
    return {
        "appointment_id": str(appt.id),
        "patient_name": patient_name,
        "doctor_name": doctor_name,
        "type": appt.type.value,
        "status": appt.status.value,
        "token_number": appt.token_number,
        "appointment_time": appt.appointment_time.strftime("%H:%M"),
        "checked_in_at": appt.checked_in_at.isoformat() if appt.checked_in_at else None,
        "is_walk_in": bool(appt.is_walk_in),
    }


async def checkin_board(hospital_id: UUID | None, db: AsyncSession) -> dict:
    """Today's appointments for the desk to work through, arrived-last.

    Cancelled appointments are dropped (nothing to do). Rows are ordered
    not-yet-arrived first, then by token / scheduled time so the desk sees
    who still needs checking in at the top.
    """
    today = date_cls.today()
    doc_filter = [Doctor.hospital_id == hospital_id] if hospital_id is not None else []

    rows = (
        await db.execute(
            select(Appointment, Patient.full_name, Doctor.full_name.label("doctor_name"))
            .join(Doctor, Appointment.doctor_id == Doctor.id)
            .join(Patient, Appointment.patient_id == Patient.id)
            .where(
                Appointment.appointment_date == today,
                Appointment.status != AppointmentStatus.cancelled,
                *doc_filter,
            )
        )
    ).all()

    board = [_checkin_row(appt, pname, dname) for appt, pname, dname in rows]
    # Not-arrived first; then by token, then by time.
    board.sort(key=lambda r: (
        r["checked_in_at"] is not None,
        r["token_number"] if r["token_number"] is not None else 9999,
        r["appointment_time"],
    ))
    return {"date": today.isoformat(), "rows": board}


async def check_in(appointment_id: UUID, db: AsyncSession) -> dict:
    """Mark a patient arrived (idempotent).

    Stamps ``checked_in_at`` once; a repeat call is a no-op that returns the
    existing row. Raises ``LookupError`` if the appointment doesn't exist,
    ``ValueError`` if it was cancelled (nothing to check in).
    """
    appt = (
        await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    ).scalar_one_or_none()
    if appt is None:
        raise LookupError("Appointment not found")
    if appt.status == AppointmentStatus.cancelled:
        raise ValueError("This appointment was cancelled and can't be checked in.")

    if appt.checked_in_at is None:
        appt.checked_in_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(appt)
        log.info("front_desk_checkin", appointment_id=str(appt.id))

    doctor = (
        await db.execute(select(Doctor).where(Doctor.id == appt.doctor_id))
    ).scalar_one()
    patient = (
        await db.execute(select(Patient).where(Patient.id == appt.patient_id))
    ).scalar_one()
    return _checkin_row(appt, patient.full_name, doctor.full_name)


# ── Billing ──────────────────────────────────────────────────────────


async def billing_board(hospital_id: UUID | None, db: AsyncSession) -> dict:
    """Today's billable appointments + their consultation-fee payment state.

    Each row carries the doctor's consultation fee and, if reception has
    already collected it, the linked invoice. Cancelled appointments are
    dropped; unpaid rows sort first.
    """
    today = date_cls.today()
    doc_filter = [Doctor.hospital_id == hospital_id] if hospital_id is not None else []

    rows = (
        await db.execute(
            select(Appointment, Patient.full_name, Doctor.full_name.label("doctor_name"),
                   Doctor.consultation_fee_inr, Invoice)
            .join(Doctor, Appointment.doctor_id == Doctor.id)
            .join(Patient, Appointment.patient_id == Patient.id)
            .outerjoin(Invoice, Invoice.appointment_id == Appointment.id)
            .where(
                Appointment.appointment_date == today,
                Appointment.status != AppointmentStatus.cancelled,
                *doc_filter,
            )
        )
    ).all()

    board = []
    for appt, pname, dname, fee, inv in rows:
        board.append({
            "appointment_id": str(appt.id),
            "patient_name": pname,
            "doctor_name": dname,
            "type": appt.type.value,
            "status": appt.status.value,
            "token_number": appt.token_number,
            "appointment_time": appt.appointment_time.strftime("%H:%M"),
            "consultation_fee": int(fee or 0) * 100,  # paise
            "invoice_id": str(inv.id) if inv else None,
            "invoice_number": inv.invoice_number if inv else None,
            "paid": bool(inv and inv.status == InvoiceStatus.paid),
            "amount_paid": int(inv.amount_paid) if inv else None,  # paise
        })
    board.sort(key=lambda r: (r["paid"], r["token_number"] or 9999, r["appointment_time"]))
    return {"date": today.isoformat(), "rows": board}


async def _invoice_detail(invoice_id: UUID, db: AsyncSession) -> dict:
    """Assemble a printable invoice payload (line items + payment + names)."""
    inv = (
        await db.execute(select(Invoice).where(Invoice.id == invoice_id))
    ).scalar_one_or_none()
    if inv is None:
        raise LookupError("Invoice not found")

    items = (
        await db.execute(
            select(InvoiceLineItem).where(InvoiceLineItem.invoice_id == inv.id)
        )
    ).scalars().all()
    payment = (
        await db.execute(
            select(Payment).where(Payment.invoice_id == inv.id).order_by(Payment.paid_at.desc())
        )
    ).scalars().first()
    patient = (
        await db.execute(select(Patient).where(Patient.id == inv.patient_id))
    ).scalar_one()

    doctor_name = None
    if inv.appointment_id is not None:
        doctor_name = (
            await db.execute(
                select(Doctor.full_name)
                .join(Appointment, Appointment.doctor_id == Doctor.id)
                .where(Appointment.id == inv.appointment_id)
            )
        ).scalar_one_or_none()
    hospital_name = None
    if inv.hospital_id is not None:
        from app.models.hospital import Hospital
        hospital_name = (
            await db.execute(select(Hospital.name_en).where(Hospital.id == inv.hospital_id))
        ).scalar_one_or_none()

    return {
        "invoice_id": str(inv.id),
        "invoice_number": inv.invoice_number,
        "invoice_date": inv.invoice_date.isoformat(),
        "status": inv.status.value,
        "hospital_name": hospital_name,
        "patient_name": patient.full_name,
        "doctor_name": doctor_name,
        "line_items": [
            {"description": li.description, "quantity": li.quantity,
             "unit_price": int(li.unit_price), "total": int(li.total)}  # paise
            for li in items
        ],
        "subtotal": int(inv.subtotal),     # paise
        "discount": int(inv.discount),     # paise
        "tax": int(inv.tax),               # paise
        "total": int(inv.total),           # paise
        "amount_paid": int(inv.amount_paid),  # paise
        "method": payment.method.value if payment else None,
        "receipt_no": payment.receipt_no if payment else None,
        "paid_at": payment.paid_at.isoformat() if payment else None,
    }


async def get_invoice(invoice_id: UUID, db: AsyncSession) -> dict:
    """Printable invoice detail. Raises ``LookupError`` if not found."""
    return await _invoice_detail(invoice_id, db)


async def collect_fee(
    appointment_id: UUID,
    amount: int | None,
    method: str,
    recorded_by: UUID | None,
    db: AsyncSession,
) -> dict:
    """Collect the consultation fee for an appointment (idempotent).

    ``amount`` is in **paise** (the money invariant); when omitted it falls
    back to the doctor's ``consultation_fee_inr`` (rupees) × 100.

    Creates a one-line (consultation) invoice marked ``paid`` plus a
    ``Payment`` record. If a fee was already collected for this appointment
    the existing invoice is returned unchanged — no double charge.

    Raises ``LookupError`` (appointment missing) / ``ValueError`` (cancelled
    appointment or bad payment method).
    """
    try:
        method_enum = PaymentMethod(method)
    except ValueError as exc:
        raise ValueError("Invalid payment method.") from exc

    appt = (
        await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    ).scalar_one_or_none()
    if appt is None:
        raise LookupError("Appointment not found")
    if appt.status == AppointmentStatus.cancelled:
        raise ValueError("This appointment was cancelled — nothing to bill.")

    # Idempotency: already billed → return the existing invoice.
    existing = (
        await db.execute(select(Invoice).where(Invoice.appointment_id == appointment_id))
    ).scalar_one_or_none()
    if existing is not None:
        return await _invoice_detail(existing.id, db)

    doctor = (
        await db.execute(select(Doctor).where(Doctor.id == appt.doctor_id))
    ).scalar_one()
    # Money invariant: store paise. `amount` arrives in paise; the doctor's
    # consultation_fee_inr is rupees, so scale it ×100 on the fallback.
    fee = int(amount) if amount is not None else int(doctor.consultation_fee_inr or 0) * 100
    now = datetime.now(timezone.utc)

    # E3: route through the consolidated billing core (account → charge →
    # invoice → payment) so reception's collection lands on one accrual ledger
    # instead of writing an invoice directly.
    account = await account_service.get_or_create_account(
        db, appt.patient_id,
        appointment_id=appt.id, hospital_id=appt.hospital_id, created_by=recorded_by,
    )
    charge = await account_service.post_charge(
        db, account,
        source=ChargeSource.front_desk,
        category=LineItemCategory.consultation,
        description=f"Consultation — {doctor.full_name}",
        description_hi=f"परामर्श — {doctor.full_name}",
        quantity=1, unit_price_paise=fee, is_taxable=False,
        posted_by=recorded_by,
    )
    inv = await account_service.generate_invoice(
        db, account,
        invoice_number=f"INV-{now:%Y%m%d}-{str(appt.id)[:6].upper()}",
        status=InvoiceStatus.paid, charges=[charge], mark_paid_paise=fee,
        created_by=recorded_by,
    )
    await account_service.record_payment(
        db, invoice=inv, account=account, amount_paise=fee, method=method_enum,
        receipt_no=f"RCP-{now:%Y%m%d}-{str(inv.id)[:6].upper()}",
        recorded_by=recorded_by, paid_at=now,
    )
    await db.commit()
    log.info("front_desk_fee_collected", invoice_id=str(inv.id), appointment_id=str(appt.id))
    return await _invoice_detail(inv.id, db)
