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
are no longer linked to anyone — never another linked patient's messages. The
Phase 7 analytics tables follow the same rule; where a number survives because
it still serves someone else, its conversations are merely unlinked from the
erased patient rather than deleted.

Phase 7 — the derived-analytics split
-------------------------------------
The analytics layer (``whatsapp_conversations`` and friends) is derived from
message content, so without explicit handling it would become an un-purgeable
shadow copy of exactly the data this module exists to delete. Instead:

  - **Free text** (conversation ``summary`` / ``unresolved_query`` /
    ``entities``, and the contact's Meta ``display_name``) is personal data and
    is nulled on the *same clock* as the messages.
  - **Derived scores and labels** (sentiment, intent, token counts, latency,
    counters) are not personal data and are retained, so the dashboard keeps
    its long-range trends after the conversations themselves are gone.

Per-message analytics needs no explicit handling: its ``message_id`` FK is
``ON DELETE CASCADE``, so purging a message takes its telemetry with it.

Audit: both operations write an ``audit_logs`` row (``user_id=None`` — a
scheduler tick or a rights-flow call, the same actorless pattern Phases 1–5
use), so the erasure/purge is itself part of the compliance trail it serves.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.consent import Consent
from app.models.whatsapp_analytics import (
    WhatsAppContactProfile,
    WhatsAppConversation,
    WhatsAppConversationAnalytics,
)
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

    Phase 7 also redacts the derived analytics free text on the same clock (see
    :func:`_redact_expired_analytics_text`) — without that, the analytics layer
    would quietly become an un-purgeable second copy of exactly the personal
    data this job exists to delete.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(
        days=settings.WHATSAPP_MESSAGE_RETENTION_DAYS
    )
    result = await db.execute(
        delete(WhatsAppMessage).where(WhatsAppMessage.created_at < cutoff)
    )
    count = result.rowcount or 0

    redacted = await _redact_expired_analytics_text(db, cutoff)

    if count or redacted:
        _audit(
            db,
            action="whatsapp.retention.purged",
            resource_type="whatsapp_message",
            resource_id=None,  # bulk op — no single row; count is in metadata
            metadata={
                "purged_count": count,
                "analytics_redacted": redacted,
                "retention_days": settings.WHATSAPP_MESSAGE_RETENTION_DAYS,
            },
        )
    await db.commit()
    if count or redacted:
        log.info("whatsapp_messages_purged", count=count, analytics_redacted=redacted)
    return count


async def _redact_expired_analytics_text(db: AsyncSession, cutoff: datetime) -> int:
    """Null the free-text columns on expired analytics rows. Returns rows touched.

    The Phase 7 split, and the reason long-range analytics and DPDP minimisation
    are compatible here rather than opposed:

      - **Free text** (``summary``, ``unresolved_query``, ``entities``, and the
        contact's Meta ``display_name``) is derived from patient messages, so it
        is personal data and dies on the same clock as the messages.
      - **Derived scores and labels** (sentiment, intent, token counts, latency,
        counters) are not personal data and are retained, so the dashboard keeps
        its multi-year trends after the underlying conversations are gone.

    Redaction, not deletion: dropping the analytics row would also drop the
    aggregate that the trend lines are computed from, which is the outcome this
    design specifically avoids. The conversation row itself is kept for the same
    reason — it holds only counts and timings once its messages are purged, and
    the ON DELETE CASCADE from ``whatsapp_messages`` has already removed the
    per-message telemetry that did contain text.
    """
    expired_conversations = select(WhatsAppConversation.id).where(
        WhatsAppConversation.last_message_at < cutoff
    )

    result = await db.execute(
        update(WhatsAppConversationAnalytics)
        .where(
            WhatsAppConversationAnalytics.conversation_id.in_(expired_conversations),
            # Idempotent: only touch rows that still hold text, so a daily
            # re-run doesn't inflate the audited count forever.
            or_(
                WhatsAppConversationAnalytics.summary.is_not(None),
                WhatsAppConversationAnalytics.unresolved_query.is_not(None),
            ),
        )
        .values(summary=None, unresolved_query=None, entities={})
    )
    redacted = result.rowcount or 0

    stale_contacts = select(WhatsAppContactProfile.wa_id).where(
        WhatsAppContactProfile.last_seen_at < cutoff,
        WhatsAppContactProfile.display_name.is_not(None),
    )
    name_result = await db.execute(
        update(WhatsAppContactProfile)
        .where(WhatsAppContactProfile.wa_id.in_(stale_contacts))
        .values(display_name=None)
    )
    return redacted + (name_result.rowcount or 0)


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
        # Phase 7 — the analytics layer is erased under the same shared-number
        # rule as the message log, so a rights request cannot leave a derived
        # copy behind.
        "conversations": 0,
        "contact_profiles": 0,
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

            # Same shared-number rule for the Phase 7 analytics layer. Deleting
            # the conversation cascades to its per-message and per-conversation
            # analytics and its funnel events, so one delete clears the whole
            # derived footprint for that number.
            res = await db.execute(
                delete(WhatsAppConversation).where(WhatsAppConversation.wa_id == wa_id)
            )
            counts["conversations"] += res.rowcount or 0

            res = await db.execute(
                delete(WhatsAppContactProfile).where(
                    WhatsAppContactProfile.wa_id == wa_id
                )
            )
            counts["contact_profiles"] += res.rowcount or 0
        else:
            # The number still serves another patient, so its conversations
            # stay — but they must stop pointing at the erased patient.
            await db.execute(
                update(WhatsAppConversation)
                .where(WhatsAppConversation.patient_id == patient_id)
                .values(patient_id=None)
            )
            await db.execute(
                update(WhatsAppContactProfile)
                .where(WhatsAppContactProfile.patient_id == patient_id)
                .values(patient_id=None)
            )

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
