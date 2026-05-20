"""Billing endpoints — invoices, payments, and billing summary.

- ``GET /api/billing/patient/{patient_id}``           — list invoices
- ``GET /api/billing/{invoice_id}``                   — invoice detail
- ``GET /api/billing/patient/{patient_id}/summary``   — billing summary
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.invoice import InvoiceDetail, InvoiceListItem
from app.services import billing_service

router = APIRouter(prefix="/api/billing", tags=["billing"])


@router.get("/patient/{patient_id}", response_model=list[InvoiceListItem])
async def list_invoices(
    patient_id: UUID,
    inv_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[InvoiceListItem]:
    rows = await billing_service.get_invoices(patient_id, db, inv_status, page, size)
    return [InvoiceListItem(**r) for r in rows]


@router.get("/patient/{patient_id}/summary")
async def get_billing_summary(
    patient_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await billing_service.get_billing_summary(patient_id, db)


@router.get("/{invoice_id}", response_model=InvoiceDetail)
async def get_invoice(
    invoice_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> InvoiceDetail:
    data = await billing_service.get_invoice_detail(invoice_id, db)
    if not data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    return InvoiceDetail(**data)
