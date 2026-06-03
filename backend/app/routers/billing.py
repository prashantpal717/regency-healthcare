"""Billing endpoints — invoices, payments, and billing summary.

- ``GET /api/billing/patient/{patient_id}``           — list invoices
- ``GET /api/billing/{invoice_id}``                   — invoice detail
- ``GET /api/billing/patient/{patient_id}/summary``   — billing summary

**Auth (E3):** these reads expose financial PII, so every route now requires
a token. Staff (any non-patient role) may read any patient's billing; a
patient may read only their own — or a dependent's when an active caregiver
relationship exists (mirrors the ``X-Acting-For`` resolution used elsewhere).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_user
from app.schemas.invoice import InvoiceDetail, InvoiceListItem
from app.services import billing_service

router = APIRouter(prefix="/api/billing", tags=["billing"])


async def _authorize_patient_read(
    user: CurrentUser, patient_id: UUID, db: AsyncSession
) -> None:
    """Allow staff to read any patient; restrict patients to self + dependents.

    Raises ``HTTPException 403`` when a patient requests billing that is
    neither their own nor a dependent they actively care for.
    """
    if user.role != "patient":
        return  # any staff role may view billing
    if user.patient_id == patient_id:
        return
    # Caregiver reading a dependent's billing — validate the relationship.
    from app.services.caregiver_service import _load_active_relationship_by_patient

    try:
        await _load_active_relationship_by_patient(user.user_id, patient_id, db)
    except PermissionError as exc:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Not authorised to view this patient's billing"
        ) from exc


@router.get("/patient/{patient_id}", response_model=list[InvoiceListItem])
async def list_invoices(
    patient_id: UUID,
    inv_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[InvoiceListItem]:
    await _authorize_patient_read(user, patient_id, db)
    rows = await billing_service.get_invoices(patient_id, db, inv_status, page, size)
    return [InvoiceListItem(**r) for r in rows]


@router.get("/patient/{patient_id}/summary")
async def get_billing_summary(
    patient_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _authorize_patient_read(user, patient_id, db)
    return await billing_service.get_billing_summary(patient_id, db)


@router.get("/{invoice_id}", response_model=InvoiceDetail)
async def get_invoice(
    invoice_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InvoiceDetail:
    data = await billing_service.get_invoice_detail(invoice_id, db)
    if not data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    await _authorize_patient_read(user, data["patient_id"], db)
    return InvoiceDetail(**data)
