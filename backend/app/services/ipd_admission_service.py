"""IPD admission-request lifecycle & admit-wizard orchestration (G3 + admit desk).

Two responsibilities that sit *in front of* the core ADT mechanics in
:mod:`app.services.ipd_service`:

1. **Admission requests** — a doctor's "advise admission" action on an
   encounter (:func:`create_request`), worked as a queue by Front Desk /
   IPD coordinators (:func:`list_requests`, :func:`decide_request`).
2. **Admit-wizard orchestration** (:func:`admit_patient`) — turns a
   request (or a direct/emergency admit with no prior request) into a real
   :class:`~app.models.ipd.Admission` via ``ipd_service.create_admission``,
   captures DPDP consent when asked, and closes the originating request.

Design (per ``services/CLAUDE.md``): no FastAPI imports; domain errors as
``ValueError``/``LookupError``; no explicit audit calls (``AuditMiddleware``
captures row mutations on the route).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.consent import Consent
from app.models.doctor import Doctor
from app.models.ipd import (
    Admission,
    AdmissionRequest,
    AdmissionRequestStatus,
    AdmissionRequestUrgency,
    BedClass,
    WardType,
)
from app.models.patient import Patient
from app.schemas.patient import DPDP_POLICY_VERSION
from app.services import ipd_service
from app.services.billing import account_service, claim_service

_CONSENT_PURPOSE = "ipd_admission"


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _request_dict(db: AsyncSession, req: AdmissionRequest) -> dict[str, Any]:
    patient = await db.get(Patient, req.patient_id)
    doctor = await db.get(Doctor, req.requested_by)
    return {
        "id": req.id,
        "patient_id": req.patient_id,
        "patient_name": patient.full_name if patient else "Unknown",
        "encounter_id": req.encounter_id,
        "requested_by": req.requested_by,
        "doctor_name": doctor.full_name if doctor else None,
        "urgency": req.urgency.value,
        "preferred_ward_type": req.preferred_ward_type.value if req.preferred_ward_type else None,
        "preferred_bed_class": req.preferred_bed_class.value if req.preferred_bed_class else None,
        "provisional_diagnosis": req.provisional_diagnosis,
        "status": req.status.value,
        "decided_by": req.decided_by,
        "decided_at": req.decided_at,
        "admission_id": req.admission_id,
        "notes": req.notes,
        "created_at": req.created_at,
    }


# ── Admission requests (G3) ─────────────────────────────────────────────────

async def create_request(
    db: AsyncSession,
    *,
    patient_id: UUID,
    requested_by: UUID,
    encounter_id: UUID | None = None,
    urgency: str = "routine",
    preferred_ward_type: str | None = None,
    preferred_bed_class: str | None = None,
    provisional_diagnosis: str | None = None,
) -> dict[str, Any]:
    """A doctor advises admission for a patient — queues a request.

    Raises:
        LookupError: Patient or requesting doctor not found.
        ValueError: ``urgency`` is not a recognised value.
    """
    patient = await db.get(Patient, patient_id)
    if patient is None:
        raise LookupError("Patient not found")
    doctor = await db.get(Doctor, requested_by)
    if doctor is None:
        raise LookupError("Requesting doctor not found")

    req = AdmissionRequest(
        patient_id=patient_id,
        requested_by=requested_by,
        encounter_id=encounter_id,
        urgency=AdmissionRequestUrgency(urgency),
        preferred_ward_type=WardType(preferred_ward_type) if preferred_ward_type else None,
        preferred_bed_class=BedClass(preferred_bed_class) if preferred_bed_class else None,
        provisional_diagnosis=provisional_diagnosis,
        status=AdmissionRequestStatus.requested,
    )
    db.add(req)
    await db.flush()
    return await _request_dict(db, req)


async def list_requests(
    db: AsyncSession, *, status: str | None = None
) -> list[dict[str, Any]]:
    """List admission requests, newest first; optionally filter by status."""
    stmt = select(AdmissionRequest)
    if status is not None:
        stmt = stmt.where(AdmissionRequest.status == status)
    rows = (
        await db.execute(stmt.order_by(AdmissionRequest.created_at.desc()))
    ).scalars().all()
    return [await _request_dict(db, r) for r in rows]


async def get_request(db: AsyncSession, request_id: UUID) -> AdmissionRequest:
    req = await db.get(AdmissionRequest, request_id)
    if req is None:
        raise LookupError("Admission request not found")
    return req


async def decide_request(
    db: AsyncSession,
    request_id: UUID,
    *,
    decision: str,
    decided_by: UUID | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Approve or cancel a queued request.

    Raises:
        LookupError: Request not found.
        ValueError: ``decision`` isn't ``approved``/``cancelled``, or the
            request is already ``admitted``/``cancelled``/``expired``.
    """
    if decision not in ("approved", "cancelled"):
        raise ValueError("decision must be 'approved' or 'cancelled'")
    req = await get_request(db, request_id)
    if req.status != AdmissionRequestStatus.requested:
        raise ValueError(f"Request is already {req.status.value}")

    req.status = AdmissionRequestStatus(decision)
    req.decided_by = decided_by
    req.decided_at = _now()
    if notes is not None:
        req.notes = notes
    await db.flush()
    return await _request_dict(db, req)


# ── Admit-wizard orchestration ──────────────────────────────────────────────

async def _capture_admission_consent(db: AsyncSession, patient_id: UUID) -> None:
    """Record a DPDP consent event (timestamp + policy version) for this stay.

    Unlike a one-time opt-in, each admission is its own consent event — so
    this always inserts a fresh row rather than checking for an existing one.
    """
    db.add(
        Consent(
            patient_id=patient_id,
            purpose=_CONSENT_PURPOSE,
            version=DPDP_POLICY_VERSION,
            granted_at=_now(),
            is_active=True,
        )
    )


async def admit_patient(
    db: AsyncSession,
    *,
    patient_id: UUID,
    bed_id: UUID | None = None,
    attending_doctor_id: UUID | None = None,
    hospital_id: UUID | None = None,
    admission_diagnosis: str | None = None,
    encounter_id: UUID | None = None,
    billing_account_id: UUID | None = None,
    admission_type: str | None = None,
    admission_source: str | None = None,
    payer_mode: str | None = None,
    expected_discharge_at: datetime | None = None,
    attendant: dict[str, Any] | None = None,
    admission_request_id: UUID | None = None,
    capture_consent: bool = False,
    preauth: dict[str, Any] | None = None,
    created_by: UUID | None = None,
) -> dict[str, Any]:
    """Turn a (possibly request-backed) admit-wizard submission into a real admission.

    Raises:
        LookupError: Patient, bed, or the referenced admission request not found.
        ValueError: Bed is not bookable, the referenced request is not in
            ``requested``/``approved`` state, or ``preauth`` is supplied
            without a ``billing_account_id`` (a claim always needs an
            account to attach to).
    """
    req: AdmissionRequest | None = None
    if admission_request_id is not None:
        req = await get_request(db, admission_request_id)
        if req.status not in (AdmissionRequestStatus.requested, AdmissionRequestStatus.approved):
            raise ValueError(f"Admission request is already {req.status.value}")

    if preauth is not None and billing_account_id is None:
        raise ValueError("preauth requires billing_account_id")

    if capture_consent:
        await _capture_admission_consent(db, patient_id)

    admission = await ipd_service.create_admission(
        db,
        patient_id=patient_id,
        bed_id=bed_id,
        attending_doctor_id=attending_doctor_id,
        hospital_id=hospital_id,
        admission_diagnosis=admission_diagnosis,
        encounter_id=encounter_id,
        billing_account_id=billing_account_id,
        created_by=created_by,
        admission_type=admission_type,
        admission_source=admission_source,
        payer_mode=payer_mode,
        expected_discharge_at=expected_discharge_at,
        attendant=attendant,
    )

    if req is not None:
        req.status = AdmissionRequestStatus.admitted
        req.admission_id = admission["id"]
        if req.decided_at is None:
            req.decided_at = _now()
            req.decided_by = created_by
        await db.flush()

    if preauth is not None:
        await _open_preauth_claim(
            db, billing_account_id=billing_account_id, preauth=preauth, created_by=created_by
        )

    return admission


async def _open_preauth_claim(
    db: AsyncSession,
    *,
    billing_account_id: UUID,
    preauth: dict[str, Any],
    created_by: UUID | None,
) -> dict[str, Any]:
    """Open a TPA claim at admission time and move it straight to ``preauth``.

    Mirrors the admit wizard's TPA step (D4): the claim starts life already
    carrying the pre-auth number/approved amount the front desk captured,
    rather than sitting in ``eligibility`` waiting for a separate action.
    """
    claim = await claim_service.create_claim(
        db,
        account_id=billing_account_id,
        payer_id=preauth["payer_id"],
        policy_no=preauth.get("policy_no"),
        member_id=preauth.get("member_id"),
        claimed_paise=preauth.get("estimated_cost_paise") or 0,
        created_by=created_by,
    )
    return await claim_service.apply_transition(
        db,
        claim["id"],
        "preauth",
        data={
            "preauth_no": preauth.get("preauth_no"),
            "approved_paise": preauth.get("approved_amount_paise"),
            "sum_insured_paise": preauth.get("sum_insured_paise"),
            "preauth_valid_until": preauth.get("valid_until"),
            "document_ref": preauth.get("document_ref"),
        },
        actor_id=created_by,
    )


async def billing_clearance_status(db: AsyncSession, admission_id: UUID) -> dict[str, Any]:
    """What the cashier needs before clearing the discharge billing gate.

    Raises:
        LookupError: Admission not found.
    """
    adm = await db.get(Admission, admission_id)
    if adm is None:
        raise LookupError("Admission not found")

    if adm.billing_account_id is None:
        return {
            "admission_id": admission_id,
            "billing_account_id": None,
            "outstanding_paise": 0,
            "is_clear": True,
            "claim_status": None,
        }

    summary = await account_service.account_summary(db, adm.billing_account_id)
    claims = await claim_service.list_claims(
        db, account_id=adm.billing_account_id, page=1, size=1
    )
    outstanding = max(summary["balance_paise"], 0)
    return {
        "admission_id": admission_id,
        "billing_account_id": adm.billing_account_id,
        "outstanding_paise": outstanding,
        "is_clear": outstanding == 0,
        "claim_status": claims[0]["status"] if claims else None,
    }
