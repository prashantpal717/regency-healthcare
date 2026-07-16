"""Identity linking + opt-in consent for Aria-on-WhatsApp (Phase 2).

Resolves an inbound message's ``wa_id`` (Meta's WhatsApp-formatted contact
number) to a ``Patient`` so later phases (no-show reminders, the Aria
conversational adapter) know who they're talking to. Reuses the *booking*
multi-patient-per-phone roster (:func:`app.services.booking_identity.roster`)
— **not** the separate ``CaregiverRelationship`` subsystem
(``app.services.caregiver_service``). Those are two distinct family
mechanisms in this codebase: booking identity is "patients sharing one
``User.mobile``" (the OTP-verified-phone roster a booking is made against);
``CaregiverRelationship`` is a deliberately separate ``User`` per dependent
with its own audit log. WhatsApp contacts are phones, not authenticated
sessions, so the booking roster is the only one that fits.

"Already verified" reinterpreted for a cold channel
----------------------------------------------------
``booking_identity.is_phone_verified()`` is a session-scoped Redis flag
(TTL = ``BOOKING_VERIFY_TTL``, 5 minutes) set right after an OTP — it reads
``False`` for a WhatsApp message that arrives hours after the patient last
booked anything. For auto-linking purposes "verified" instead means *a
``User`` row already exists with this mobile number*, since ``User.mobile``
is only ever populated through a prior real OTP flow (registration or
booking) in this codebase. This is a deliberate deviation from a literal
reading of the implementation plan, called out here rather than silently.

Top risk (named in the implementation plan): wrong auto-link = PHI sent to
the wrong person. Mitigated by:
    - Auto-linking only when exactly one patient is reachable under the
      number (see :func:`handle_inbound_identity`) — more than one always
      requires an explicit disambiguation tap, never a guess.
    - Re-deriving the roster server-side and checking the tapped patient id
      is actually a member of it before creating a link
      (:func:`_handle_disambiguation_reply`) — the row id Meta echoes back
      is never trusted blindly, since it round-trips through a webhook
      payload we don't control end-to-end.

Opt-in consent
--------------
Linking (auto or via disambiguation) captures a
``Consent(purpose="whatsapp_optin")`` row implicitly — there is no separate
"reply YES" step today. This is a judgment call made in the absence of an
explicit product decision on *when* consent should be captured; flagged
here (and to the user in the implementation report) as the option to
revisit, not a settled requirement. Any inbound "STOP" / "बंद करें" flips
every linked patient's opt-in consent to withdrawn and acks once — Phase 2
has no "START" handler, so the ack never promises a re-opt-in path that
doesn't exist yet.

DPDP: like ``whatsapp_service``, raw ``wa_id`` values are redacted to a
last-4-digits suffix before they ever reach a log line; every link and
consent mutation writes its own ``audit_logs`` row (``user_id=None`` — no
authenticated actor on a webhook delivery), the same actorless pattern
Phase 1 established.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.consent import Consent
from app.models.whatsapp_link import WhatsAppLink, WhatsAppLinkMethod
from app.schemas.whatsapp import WhatsAppInboundMessage
from app.services import booking_identity, whatsapp_service

log = structlog.get_logger()

_OPTIN_PURPOSE = "whatsapp_optin"
_DISAMBIG_ROW_PREFIX = "wa_patient:"
_DISAMBIG_REDIS_PREFIX = "whatsapp_disambig_prompted"
_STOP_KEYWORDS_EN = {"stop"}
_STOP_KEYWORD_HI = "बंद करें"

# Bilingual single-message prompts (identity runs before the language
# preference is reliably known, so EN + HI ship together). Layout follows the
# shared WhatsApp message system: bold title, one fact/question per line.
_DISAMBIG_BODY_TEXT = (
    "🙋 *Who is this message for?*\n\n"
    "Multiple patients are registered under this number.\n"
    "इस नंबर पर एक से अधिक मरीज़ दर्ज हैं — यह संदेश किसके लिए है?"
)
_DISAMBIG_BUTTON_TEXT = "Select / चुनें"
_OPTOUT_ACK_TEXT = (
    "✅ *You're unsubscribed.*\n\n"
    "You won't receive further WhatsApp updates from Regency Healthcare.\n"
    "आपको Regency Healthcare से और WhatsApp अपडेट नहीं मिलेंगे।\n\n"
    "📞 92 2805 2805"
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _redact(wa_id: str) -> str:
    """Last-4-digits-only form for logs — never log a full WhatsApp number."""
    if not wa_id or len(wa_id) <= 4:
        return "***"
    return f"...{wa_id[-4:]}"


def _audit(
    db: AsyncSession,
    *,
    action: str,
    resource_type: str,
    resource_id: uuid.UUID,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Append an ``audit_logs`` row. Caller commits the same transaction.

    ``user_id`` is always ``None`` — identity resolution runs from webhook
    deliveries, never an authenticated request, the same actorless pattern
    ``whatsapp_service._audit`` uses for Phase 1.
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


def to_mobile_format(wa_id: str) -> str:
    """Best-effort map of a Meta ``wa_id`` to ``User.mobile``'s bare format.

    ``wa_id`` is digits-only with country code (e.g. ``"919812345678"``);
    ``User.mobile`` is a bare 10-digit string. Only strips a leading ``"91"``
    when the id is exactly 12 digits — anything else is left unchanged, so a
    format we don't recognise fails to match rather than risking a wrong one.

    Public: the manage flows (``whatsapp_booking_service``) use it to query
    phone-anchored data under both number formats — WhatsApp-originated
    ``User`` rows store the 12-digit ``wa_id`` itself, portal-registered ones
    the bare 10-digit mobile.
    """
    digits = wa_id.strip()
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    return digits


def _is_stop_keyword(text: str | None) -> bool:
    if not text:
        return False
    if text.strip().lower() in _STOP_KEYWORDS_EN:
        return True
    return _STOP_KEYWORD_HI in text


# ── Link + consent persistence ──────────────────────────────────────────────


async def _ensure_link(
    db: AsyncSession, *, wa_id: str, patient_id: uuid.UUID, method: WhatsAppLinkMethod
) -> WhatsAppLink:
    """Idempotent ``(wa_id, patient_id)`` link creation."""
    existing = (
        await db.execute(
            select(WhatsAppLink).where(
                WhatsAppLink.wa_id == wa_id, WhatsAppLink.patient_id == patient_id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    link = WhatsAppLink(wa_id=wa_id, patient_id=patient_id, link_method=method.value)
    db.add(link)
    await db.flush()
    _audit(
        db,
        action="whatsapp.identity.linked",
        resource_type="whatsapp_link",
        resource_id=link.id,
        metadata={
            "wa_id_suffix": _redact(wa_id),
            "patient_id": str(patient_id),
            "link_method": method.value,
        },
    )
    log.info("whatsapp_identity_linked", wa_id_suffix=_redact(wa_id), link_method=method.value)
    return link


async def _capture_optin_consent(db: AsyncSession, patient_id: uuid.UUID) -> Optional[Consent]:
    """Create a ``Consent(purpose="whatsapp_optin")`` row if none exists yet.

    Never resurrects a withdrawn consent — Phase 2 has no "START" handler to
    re-opt-in through, so a withdrawn row stays withdrawn. Returns ``None``
    when a row (active or withdrawn) is already on file.
    """
    existing = (
        await db.execute(
            select(Consent).where(
                Consent.patient_id == patient_id, Consent.purpose == _OPTIN_PURPOSE
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return None

    consent = Consent(
        patient_id=patient_id,
        purpose=_OPTIN_PURPOSE,
        version=settings.WHATSAPP_OPTIN_POLICY_VERSION,
        granted_at=_now(),
        is_active=True,
    )
    db.add(consent)
    await db.flush()
    _audit(
        db,
        action="whatsapp.optin.granted",
        resource_type="consent",
        resource_id=consent.id,
        metadata={"patient_id": str(patient_id), "policy_version": consent.version},
    )
    log.info("whatsapp_optin_granted", patient_id=str(patient_id))
    return consent


async def _withdraw_optin_consent(db: AsyncSession, patient_id: uuid.UUID) -> None:
    """Flip the patient's ``whatsapp_optin`` consent to withdrawn (idempotent).

    Writes a withdrawn-on-arrival row even if the patient never had an
    on-file opt-in — a STOP must always leave :func:`is_opted_in` ``False``
    regardless of prior state.
    """
    existing = (
        await db.execute(
            select(Consent).where(
                Consent.patient_id == patient_id, Consent.purpose == _OPTIN_PURPOSE
            )
        )
    ).scalar_one_or_none()

    if existing is not None:
        if not existing.is_active:
            return
        existing.withdrawn_at = _now()
        existing.is_active = False
    else:
        now = _now()
        existing = Consent(
            patient_id=patient_id,
            purpose=_OPTIN_PURPOSE,
            version=settings.WHATSAPP_OPTIN_POLICY_VERSION,
            granted_at=now,
            withdrawn_at=now,
            is_active=False,
        )
        db.add(existing)

    await db.flush()
    _audit(
        db,
        action="whatsapp.optin.withdrawn",
        resource_type="consent",
        resource_id=existing.id,
        metadata={"patient_id": str(patient_id)},
    )
    log.info("whatsapp_optin_withdrawn", patient_id=str(patient_id))


async def is_opted_in(db: AsyncSession, patient_id: uuid.UUID) -> bool:
    """Whether this patient currently has an active ``whatsapp_optin`` consent.

    Public contract for Phase 3+ outbound callers (no-show reminders, etc.)
    to consult before sending non-service content. Not wired into any sender
    yet — ``whatsapp_service.send_text``/``send_template`` stay patient-
    agnostic transport with no consent check baked in by design; enforcement
    is each future caller's job, not this transport layer's.
    """
    existing = (
        await db.execute(
            select(Consent).where(
                Consent.patient_id == patient_id,
                Consent.purpose == _OPTIN_PURPOSE,
                Consent.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    return existing is not None


async def linked_patient(db: AsyncSession, wa_id: str):
    """The ``Patient`` this WhatsApp number currently speaks for, or ``None``.

    The ``wa_id`` is the channel's unique identity anchor: this resolves the
    most recent ``whatsapp_links`` row (a later disambiguation tap supersedes
    an earlier auto-link) so downstream consumers — the Aria adapter's
    personalised greeting/replies, the booking flow's name pre-fill — all
    agree on who the contact is. Read-only; linking itself stays in
    :func:`handle_inbound_identity`.
    """
    from app.models.patient import Patient

    link = (
        await db.execute(
            select(WhatsAppLink)
            .where(WhatsAppLink.wa_id == wa_id)
            .order_by(WhatsAppLink.created_at.desc())
        )
    ).scalars().first()
    if link is None:
        return None
    return await db.get(Patient, link.patient_id)


async def main_account_holder(db: AsyncSession, wa_id: str):
    """The *primary* patient behind this number — the account holder, not a
    dependent — or ``None`` when the number is unregistered.

    :func:`linked_patient` follows the most recent ``whatsapp_links`` row,
    which after a disambiguation tap (or a family-member booking) can point
    at a dependent — so greeting/general-conversation code that used it
    could end up addressing a child instead of the parent holding the phone.
    General (non-booking) conversation must always address the main account
    holder: the oldest ``Patient`` directly owned by the phone's ``User``
    (dependents attach later, via the caregiver relationship or as
    ``user_id IS NULL`` rows — the same oldest-own-wins convention
    ``auth_service`` / ``voice_service.lookup_patient_by_phone`` use).
    Falls back to :func:`linked_patient` for numbers whose link exists but
    whose ``User`` row doesn't match either phone format.
    """
    from app.models.patient import Patient
    from app.models.user import User

    for phone in dict.fromkeys([to_mobile_format(wa_id), wa_id]):
        user = (
            await db.execute(select(User).where(User.mobile == phone))
        ).scalar_one_or_none()
        if user is None:
            continue
        patient = (
            await db.execute(
                select(Patient)
                .where(Patient.user_id == user.id)
                .order_by(Patient.created_at.asc())
                .limit(1)
            )
        ).scalars().first()
        if patient is not None:
            return patient
    return await linked_patient(db, wa_id)


async def link_patient(
    db: AsyncSession, wa_id: str, patient_id: uuid.UUID
) -> None:
    """Public link + opt-in capture for a patient this module didn't resolve.

    Used by the booking flow's new-user onboarding (the patient row was just
    created from details the contact typed *on this very number*, so the
    link is as trustworthy as an auto-link). Adds rows without committing —
    the caller owns the transaction, matching the service-layer convention.
    """
    await _ensure_link(
        db, wa_id=wa_id, patient_id=patient_id, method=WhatsAppLinkMethod.auto_verified_phone
    )
    await _capture_optin_consent(db, patient_id)


# ── Disambiguation prompt (Redis TTL guard against re-prompting) ───────────


def _disambig_key(wa_id: str) -> str:
    return f"{_DISAMBIG_REDIS_PREFIX}:{wa_id}"


async def _disambig_already_prompted(redis: Any, wa_id: str) -> bool:
    return bool(await redis.get(_disambig_key(wa_id)))


async def _mark_disambig_prompted(redis: Any, wa_id: str) -> None:
    await redis.setex(
        _disambig_key(wa_id), settings.WHATSAPP_DISAMBIG_PROMPT_TTL_SECONDS, "1"
    )


async def _send_disambiguation_prompt(
    db: AsyncSession, wa_id: str, patients: list[dict[str, Any]]
) -> None:
    """Send the "who is this for?" Interactive List, one row per patient.

    Row ``title`` is truncated to Meta's 24-char cap. Capped at 10 rows
    (Meta's hard limit on a list message) — a phone with more than 10
    registered patients is not a real-world case this needs to handle.
    """
    rows = [
        {
            "id": f"{_DISAMBIG_ROW_PREFIX}{p['id']}",
            "title": p["name"][:24],
            **({"description": f"Age {p['age']}"} if p.get("age") is not None else {}),
        }
        for p in patients[:10]
    ]
    await whatsapp_service.send_interactive_list(
        db,
        wa_id,
        body_text=_DISAMBIG_BODY_TEXT,
        button_text=_DISAMBIG_BUTTON_TEXT,
        rows=rows,
    )


# ── Inbound branches ────────────────────────────────────────────────────────


async def _handle_optout(db: AsyncSession, wa_id: str) -> None:
    links = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.wa_id == wa_id))
    ).scalars().all()
    if not links:
        return  # nothing on file to opt out of

    for link in links:
        await _withdraw_optin_consent(db, link.patient_id)
    await db.commit()
    log.info("whatsapp_optout_processed", wa_id_suffix=_redact(wa_id), patients=len(links))
    await whatsapp_service.send_text(db, wa_id, _OPTOUT_ACK_TEXT)


async def _handle_disambiguation_reply(db: AsyncSession, wa_id: str, row_id: str) -> None:
    patient_id_str = row_id[len(_DISAMBIG_ROW_PREFIX):]
    try:
        patient_id = uuid.UUID(patient_id_str)
    except ValueError:
        log.warning("whatsapp_disambig_reply_bad_row_id", wa_id_suffix=_redact(wa_id))
        return

    # Re-derive the roster server-side rather than trusting the tapped row id
    # blindly — see the module docstring's top-risk mitigation.
    phone = to_mobile_format(wa_id)
    patients = await booking_identity.roster(phone, db)
    matched = next((p for p in patients if p["id"] == str(patient_id)), None)
    if matched is None:
        log.warning("whatsapp_disambig_reply_not_in_roster", wa_id_suffix=_redact(wa_id))
        return

    await _ensure_link(
        db, wa_id=wa_id, patient_id=patient_id, method=WhatsAppLinkMethod.disambiguation_reply
    )
    await _capture_optin_consent(db, patient_id)
    await db.commit()
    log.info("whatsapp_disambiguation_resolved", wa_id_suffix=_redact(wa_id))

    name = matched["name"]
    await whatsapp_service.send_text(
        db,
        wa_id,
        f"✅ *Thanks — noted!*\n\n"
        f"We'll use this number for *{name}*'s updates.\n"
        f"हम इस नंबर का उपयोग *{name}* के अपडेट के लिए करेंगे। 🙏",
    )


async def _handle_auto_link_or_prompt(db: AsyncSession, redis: Any, wa_id: str) -> bool:
    """Returns ``True`` only when a disambiguation prompt was just sent.

    A freshly-sent prompt is this turn's whole reply, so the router must not
    also hand the same inbound message to Phase 4's Aria adapter. The silent
    auto-link and "no roster" cases return ``False`` — nothing was sent to
    the patient, so Aria should still get a turn at this message.
    """
    already_linked = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.wa_id == wa_id))
    ).scalars().first()
    if already_linked is not None:
        return False  # already resolved (auto-link or a prior disambiguation)

    phone = to_mobile_format(wa_id)
    patients = await booking_identity.roster(phone, db)
    if not patients:
        return False  # no registered User under this number — nothing to link yet

    if len(patients) == 1:
        patient_id = uuid.UUID(patients[0]["id"])
        await _ensure_link(
            db, wa_id=wa_id, patient_id=patient_id, method=WhatsAppLinkMethod.auto_verified_phone
        )
        await _capture_optin_consent(db, patient_id)
        await db.commit()
        return False  # silent — no reply sent, Aria should still answer

    # More than one patient under this number — never guess; ask, at most
    # once per WHATSAPP_DISAMBIG_PROMPT_TTL_SECONDS.
    if await _disambig_already_prompted(redis, wa_id):
        return False  # already asked recently — let Aria answer this turn instead
    await _send_disambiguation_prompt(db, wa_id, patients)
    await _mark_disambig_prompted(redis, wa_id)
    return True


# ── Top-level dispatcher (called by the webhook router) ────────────────────


async def handle_inbound_identity(
    db: AsyncSession, redis: Any, message: WhatsAppInboundMessage
) -> bool:
    """Resolve identity for one inbound message: opt-out, disambiguation, or auto-link.

    Called by the webhook router immediately after
    :func:`whatsapp_service.record_inbound`. Branch precedence:

    1. **STOP** (``"stop"`` or ``"बंद करें"``) — withdraw consent for every
       patient currently linked to this ``wa_id``. Wins even if a
       disambiguation prompt is outstanding.
    2. **Disambiguation list-reply** — a tap on a previously-sent "who is
       this for?" row. Finalises the link for that patient only after
       re-confirming server-side that the id actually belongs to this
       number's roster.
    3. **No link yet** — look up the roster for this number. Exactly one
       patient auto-links silently (Phase 4 owns the first real reply, not
       this resolver); more than one sends the disambiguation prompt
       (rate-limited); zero leaves the contact unresolved.

    Never raises — the router already wraps each message in its own
    try/except/rollback, the same offline-first contract
    ``record_inbound`` follows.

    Returns:
        ``True`` when this call already sent the patient a substantive reply
        (an opt-out ack, a disambiguation-resolved ack, or a freshly-sent
        disambiguation prompt) — the router must not also route the message
        to Phase 4's Aria adapter this turn. ``False`` otherwise (silent
        auto-link, no roster match, or a rate-limited repeat prompt), so
        Aria still gets a turn at the message.
    """
    wa_id = message.from_
    text = message.extract_text()

    if _is_stop_keyword(text):
        await _handle_optout(db, wa_id)
        return True

    list_reply = message.interactive.list_reply if message.interactive else None
    if list_reply is not None and list_reply.id.startswith(_DISAMBIG_ROW_PREFIX):
        await _handle_disambiguation_reply(db, wa_id, list_reply.id)
        return True

    return await _handle_auto_link_or_prompt(db, redis, wa_id)
