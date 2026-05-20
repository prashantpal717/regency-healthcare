"""Billing service — invoice management and payment tracking."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.hospital import Hospital
from app.models.invoice import Invoice, InvoiceLineItem, Payment

log = structlog.get_logger()


async def get_invoices(
    patient_id: UUID,
    db: AsyncSession,
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> list[dict[str, Any]]:
    q = (
        select(Invoice, Hospital)
        .outerjoin(Hospital, Invoice.hospital_id == Hospital.id)
        .where(Invoice.patient_id == patient_id)
    )
    if status:
        q = q.where(Invoice.status == status)
    q = q.order_by(Invoice.invoice_date.desc()).offset((page - 1) * size).limit(size)

    rows = (await db.execute(q)).all()
    return [
        {
            "id": r.Invoice.id,
            "status": r.Invoice.status.value,
            "invoice_date": r.Invoice.invoice_date,
            "invoice_number": r.Invoice.invoice_number,
            "total": r.Invoice.total,
            "amount_paid": r.Invoice.amount_paid,
            "due_date": r.Invoice.due_date,
            "hospital_name": r.Hospital.name_en if r.Hospital else None,
        }
        for r in rows
    ]


async def get_invoice_detail(
    invoice_id: UUID, db: AsyncSession
) -> dict[str, Any] | None:
    inv = (
        await db.execute(
            select(Invoice)
            .options(
                selectinload(Invoice.line_items),
                selectinload(Invoice.payments),
            )
            .where(Invoice.id == invoice_id)
        )
    ).scalar_one_or_none()

    if not inv:
        return None

    hospital = None
    if inv.hospital_id:
        hospital = (
            await db.execute(select(Hospital).where(Hospital.id == inv.hospital_id))
        ).scalar_one_or_none()

    return {
        "id": inv.id,
        "patient_id": inv.patient_id,
        "status": inv.status.value,
        "invoice_date": inv.invoice_date,
        "invoice_number": inv.invoice_number,
        "subtotal": inv.subtotal,
        "discount": inv.discount,
        "tax": inv.tax,
        "total": inv.total,
        "amount_paid": inv.amount_paid,
        "due_date": inv.due_date,
        "hospital_name": hospital.name_en if hospital else None,
        "line_items": [
            {
                "id": li.id,
                "description": li.description,
                "description_hi": li.description_hi,
                "category": li.category.value,
                "quantity": li.quantity,
                "unit_price": li.unit_price,
                "total": li.total,
            }
            for li in inv.line_items
        ],
        "payments": [
            {
                "id": p.id,
                "amount": p.amount,
                "method": p.method.value,
                "reference_no": p.reference_no,
                "receipt_no": p.receipt_no,
                "paid_at": p.paid_at,
            }
            for p in inv.payments
        ],
    }


async def get_billing_summary(patient_id: UUID, db: AsyncSession) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(Invoice)
            .where(Invoice.patient_id == patient_id)
        )
    ).scalars().all()

    total_billed = sum(inv.total for inv in rows)
    total_paid = sum(inv.amount_paid for inv in rows)
    outstanding = total_billed - total_paid
    unpaid_count = sum(1 for inv in rows if inv.status.value in ("unpaid", "partial"))

    return {
        "total_billed": total_billed,
        "total_paid": total_paid,
        "outstanding": outstanding,
        "unpaid_count": unpaid_count,
        "invoice_count": len(rows),
    }
