"""DPDP retention + erasure for Aria-on-WhatsApp data (Phase 6 — compliance hardening).

Two responsibilities, both flagged as Phase-6 gates by the implementation plan:

retention
    :func:`purge_expired_messages` hard-deletes ``whatsapp_messages`` rows older
    than ``WHATSAPP_MESSAGE_RETENTION_DAYS``. Those rows hold the contact's
    number and any free text the patient sent — personal data under DPDP that
    should not be kept indefinitely. The minimised ``audit_logs`` trail
    (redacted wa_id suffix + message type only, never the body) is the durable
    compliance record that survives the purge, so deleting the message log
    loses no audit evidence. Driven daily by ``tasks.whatsapp_retention``.

erasure (right to erasure / correction under DPDP)
    :func:`erase_patient_whatsapp_data` removes one patient's WhatsApp footprint
    — links, no-show checks, the outbound-reminder ledger, the opt-in consent,
    and (carefully) the channel message log. This is the primitive a
    patient-rights / Grievance-Officer flow calls; it is intentionally not an
    HTTP endpoint here (no such rights flow exists yet to gate it, and inventing
    an unauthenticated deletion route would be its own risk).

Shared-number safety
--------------------
``whatsapp_messages`` are keyed by ``wa_id``, not ``patient_id`` (a family
number can serve several patients). Erasing one patient therefore deletes the
channel message log only for numbers that, once *this* patient's link is gone,
are no longer linked to anyone — never another linked patient's messages.

Audit: both operations write an ``audit_logs`` row (``user_id=None`` — a
scheduler tick or a rights-flow call, the same actorless pattern Phases 1–5
use), so the erasure/purge is itself part of the compliance trail it serves.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.consent import Consent
from app.models.whatsapp_link import WhatsAppLink
from app.models.whatsapp_message import WhatsAppMessage
from app.models.whatsapp_noshow_check import WhatsAppNoShowCheck
from app.models.whatsapp_outbound_dispatch import WhatsAppOutboundDispatch

log = structlog.get_logger()

# Must match whatsapp_identity_service._OPTIN_PURPOSE.
_OPTIN_PURPOSE = "whatsapp_optin"


def _audit(
    db: AsyncSession,
    *,
    action: str,
    resource_type: str,
    resource_id: uuid.UUID | None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Append an ``audit_logs`` row. Caller commits the same transaction.

    ``user_id`` is ``None`` — retention runs from a scheduler tick and erasure
    from a rights-flow call, neither an authenticated request, the same
    actorless pattern the rest of the WhatsApp module uses.
    """
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=None,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


async def purge_expired_messages(db: AsyncSession) -> int:
    """Hard-delete ``whatsapp_messages`` past the retention horizon. Returns the count.

    The cutoff comparison runs in SQL (no Python tz-compare), so it behaves the
    same on Postgres and the SQLite test DB. A purge is audited only when it
    actually removed rows.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(
        days=settings.WHATSAPP_MESSAGE_RETENTION_DAYS
    )
    result = await db.execute(
        delete(WhatsAppMessage).where(WhatsAppMessage.created_at < cutoff)
    )
    count = result.rowcount or 0
    if count:
        _audit(
            db,
            action="whatsapp.retention.purged",
            resource_type="whatsapp_message",
            resource_id=None,  # bulk op — no single row; count is in metadata
            metadata={
                "purged_count": count,
                "retention_days": settings.WHATSAPP_MESSAGE_RETENTION_DAYS,
            },
        )
    await db.commit()
    if count:
        log.info("whatsapp_messages_purged", count=count)
    return count


async def erase_patient_whatsapp_data(
    db: AsyncSession, patient_id: uuid.UUID
) -> dict[str, int]:
    """Erase one patient's WhatsApp footprint. Returns per-table delete counts.

    Deletes the patient's links, no-show checks, outbound-reminder ledger rows,
    and opt-in consent. The channel message log is deleted only for ``wa_id``s
    that are no longer linked to any patient once this patient's link is removed
    (shared-number safety — see the module docstring).
    """
    counts = {
        "links": 0,
        "messages": 0,
        "noshow_checks": 0,
        "dispatches": 0,
        "consents": 0,
    }

    links = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.patient_id == patient_id))
    ).scalars().all()
    wa_ids = {link.wa_id for link in links}
    if links:
        await db.execute(delete(WhatsAppLink).where(WhatsAppLink.patient_id == patient_id))
        counts["links"] = len(links)
    await db.flush()

    # Only purge the message log for numbers no longer linked to anyone.
    for wa_id in wa_ids:
        still_linked = (
            await db.execute(
                select(WhatsAppLink.id).where(WhatsAppLink.wa_id == wa_id).limit(1)
            )
        ).first()
        if still_linked is None:
            res = await db.execute(
                delete(WhatsAppMessage).where(WhatsAppMessage.wa_id == wa_id)
            )
            counts["messages"] += res.rowcount or 0

    res = await db.execute(
        delete(WhatsAppNoShowCheck).where(WhatsAppNoShowCheck.patient_id == patient_id)
    )
    counts["noshow_checks"] = res.rowcount or 0

    res = await db.execute(
        delete(WhatsAppOutboundDispatch).where(
            WhatsAppOutboundDispatch.patient_id == patient_id
        )
    )
    counts["dispatches"] = res.rowcount or 0

    res = await db.execute(
        delete(Consent).where(
            Consent.patient_id == patient_id, Consent.purpose == _OPTIN_PURPOSE
        )
    )
    counts["consents"] = res.rowcount or 0

    _audit(
        db,
        action="whatsapp.erasure",
        resource_type="patient",
        resource_id=patient_id,
        metadata=counts,
    )
    await db.commit()
    log.info("whatsapp_patient_data_erased", patient_id=str(patient_id), **counts)
    return counts
