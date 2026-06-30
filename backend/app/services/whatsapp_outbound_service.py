"""Outbound use-case fan-out for Aria-on-WhatsApp (Phase 5).

Mirrors *eligible patient notifications* onto the WhatsApp channel as a
pre-approved Utility template, so a patient who already gets an in-app
notification (lab report released, appointment confirmed) also gets it on
the channel with by far the highest read rate — without every triggering
service having to learn anything about WhatsApp.

Design — the notification layer gains a WhatsApp channel, nothing else
---------------------------------------------------------------------
:func:`dispatch_for_event` is the single entry point, called by
``notification_service.create_notification`` for every notification it
commits. It is **registry-gated**: only event types present in
:data:`_EVENT_BUILDERS` ever produce a WhatsApp send; everything else
(payslips, leave decisions, and — deliberately — ``critical_lab_value``)
is an immediate no-op. This is how the existing trigger sites
(``lab_result_service`` / ``lab_histopath_service`` already emit
``lab_report_released``; ``appointment_service`` emits
``appointment_confirmed``) light up WhatsApp with no change of their own.

Why ``critical_lab_value`` is *not* in the registry
---------------------------------------------------
A critical-value alert is the one lab notification that must never land as a
WhatsApp push: it would put a clinically alarming signal on a lock screen /
family-shared device with no authentication, the exact DPDP sensitive-data
exposure the blueprint's "no clinical specifics in the message body"
rule exists to prevent. The in-app + portal path already handles it.

No clinical content in the body — ever
---------------------------------------
Every template here carries the patient's data only as a secure deep link
into the authenticated portal (built by :func:`_absolute_url`). Report-ready
sends *no* test name or value; appointment-confirmation sends booking
logistics (doctor / time / hospital) but never a specialty or diagnosis.

Best-effort, never raises
-------------------------
:func:`dispatch_for_event` swallows every error — a WhatsApp problem (Meta
down, unapproved template, unconfigured credentials) must never break the
in-app notification that already committed, nor the user request that
triggered it. The send itself is logged durably by ``whatsapp_service``
either way.

Latency note (flagged for Phase 6): the Meta Graph send is awaited inline in
whatever request called ``create_notification`` (a lab-staff release, a
patient booking). The call is best-effort and typically fast, but a slow
Meta response adds latency to that request up to ``whatsapp_service``'s send
timeout. Moving outbound sends to a background dispatcher is the right
Phase 6 hardening (it already owns rate-limit / retry / status
reconciliation) — called out rather than silently shipped inline forever.

DPDP: like every other WhatsApp module, raw ``wa_id`` values are redacted to
a last-4-digits suffix before they reach a log line, and the send writes an
``audit_logs`` row (``user_id=None`` — the trigger is a notification commit,
not an authenticated actor, the same actorless pattern Phases 1–4 use).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any, Optional

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.consent import Consent
from app.models.notification import NotificationEventType
from app.models.patient import Patient
from app.models.user import User
from app.models.whatsapp_link import WhatsAppLink
from app.models.whatsapp_message import WhatsAppMessage
from app.services import whatsapp_service

log = structlog.get_logger()

# Must match whatsapp_identity_service._OPTIN_PURPOSE — the same Consent row,
# read here (never mutated) to honour an explicit STOP.
_OPTIN_PURPOSE = "whatsapp_optin"

# Event keys for the Phase 5 sweep-driven use cases (billing/refill/pharmacy).
# Unlike report-ready / appointment-confirmation these are NOT
# ``NotificationEventType`` members: they never create an in-app Notification
# row — the sweep (``whatsapp_outbound_sweep_service``) calls
# :func:`send_use_case` directly so the change stays purely on the WhatsApp
# channel. They are still registry keys, so the same build/opt-out/audit path
# is reused.
EVENT_BILLING_REMINDER = "billing_reminder"
EVENT_REFILL_REMINDER = "refill_reminder"
EVENT_PHARMACY_READY = "pharmacy_ready"

# A builder turns one notification's (action_url, metadata) into a Meta
# template send spec: (template_name, language, components). Returning
# ``None`` skips the send for that event.
_TemplateSpec = tuple[str, str, list[dict[str, Any]]]
_Builder = Callable[[Optional[str], Optional[dict[str, Any]]], Optional[_TemplateSpec]]


# ── Small helpers (mirror the Phase 1–3 conventions) ─────────────────────────


def _redact(wa_id: str) -> str:
    """Last-4-digits-only form for logs — never log a full WhatsApp number."""
    if not wa_id or len(wa_id) <= 4:
        return "***"
    return f"...{wa_id[-4:]}"


def _audit(
    db: AsyncSession,
    *,
    action: str,
    resource_id: uuid.UUID,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Append an ``audit_logs`` row. Caller commits the same transaction.

    ``user_id`` is always ``None`` — the trigger is a notification commit
    (itself fired by a webhook, scheduler, or request), not a distinct
    authenticated actor, the same actorless pattern ``whatsapp_service``
    established in Phase 1.
    """
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=None,
            action=action,
            resource_type="whatsapp_message",
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


def _to_wa_id(mobile: str) -> str:
    """Best-effort ``User.mobile`` (bare 10-digit) → Meta ``wa_id`` (with CC).

    Mirrors ``whatsapp_noshow_service._to_wa_id`` exactly: only prepend
    ``"91"`` for a clean 10-digit number, otherwise pass through unchanged
    rather than guessing.
    """
    digits = mobile.strip()
    if len(digits) == 10 and digits.isdigit():
        return f"91{digits}"
    return digits


async def resolve_wa_id(db: AsyncSession, patient: Patient) -> Optional[str]:
    """Best-effort outbound WhatsApp number for a patient.

    Prefers an established :class:`WhatsAppLink` (a confirmed-working contact
    from a prior inbound interaction) over a guess, since a patient's
    WhatsApp number does not always match their registered booking mobile —
    wrong-number sends are the top risk this programme names. Falls back to
    deriving one from the booking mobile. Returns ``None`` when neither
    source yields a number (e.g. a caregiver dependent with no ``User`` of
    their own). Same precedence as ``whatsapp_noshow_service._resolve_wa_id``.
    """
    link = (
        await db.execute(
            select(WhatsAppLink)
            .where(WhatsAppLink.patient_id == patient.id)
            .order_by(WhatsAppLink.created_at.desc())
        )
    ).scalars().first()
    if link is not None:
        return link.wa_id

    if patient.user_id is None:
        return None
    user = await db.get(User, patient.user_id)
    if user is None or not user.mobile:
        return None
    return _to_wa_id(user.mobile)


async def has_opted_out(db: AsyncSession, patient_id: uuid.UUID) -> bool:
    """Whether this patient explicitly withdrew WhatsApp consent (sent STOP).

    Deliberately checks for an explicit withdrawal (``is_active=False``),
    not the inverse of "is opted in" — these are Utility-category service
    messages, sent on the same cold-outbound basis the no-show reminder
    uses (see ``whatsapp_noshow_service``'s "cold outbound consent" note),
    so the only hard block is an on-file STOP.
    """
    existing = (
        await db.execute(
            select(Consent).where(
                Consent.patient_id == patient_id,
                Consent.purpose == _OPTIN_PURPOSE,
                Consent.is_active.is_(False),
            )
        )
    ).scalar_one_or_none()
    return existing is not None


def _absolute_url(path: Optional[str]) -> str:
    """Turn an in-app relative ``action_url`` into a tappable portal link.

    Returns the path unchanged when it is already absolute, or when no
    ``WHATSAPP_PATIENT_PORTAL_BASE_URL`` is configured (degraded but never an
    error — consistent with the rest of WhatsApp failing soft when unset).
    """
    base = settings.WHATSAPP_PATIENT_PORTAL_BASE_URL.rstrip("/")
    if not path:
        return base
    if path.startswith(("http://", "https://")) or not base:
        return path
    return f"{base}/{path.lstrip('/')}"


# ── Per-use-case template builders ───────────────────────────────────────────


def _build_report_ready(
    action_url: Optional[str], metadata: Optional[dict[str, Any]]
) -> Optional[_TemplateSpec]:
    """Report-ready: body carries ONLY the secure deep link — no test name/values."""
    return (
        settings.WHATSAPP_REPORT_READY_TEMPLATE_NAME,
        settings.WHATSAPP_REPORT_READY_TEMPLATE_LANGUAGE,
        [{"type": "body", "parameters": [{"type": "text", "text": _absolute_url(action_url)}]}],
    )


def _build_appointment_confirmed(
    action_url: Optional[str], metadata: Optional[dict[str, Any]]
) -> Optional[_TemplateSpec]:
    """Appointment-confirmation: doctor / time / hospital + deep link, no specialty."""
    md = metadata or {}
    params = [
        md.get("doctor_name") or "your doctor",
        md.get("when_label") or "your scheduled time",
        md.get("hospital_name") or "Regency Healthcare",
        _absolute_url(action_url),
    ]
    return (
        settings.WHATSAPP_APPT_CONFIRMED_TEMPLATE_NAME,
        settings.WHATSAPP_APPT_CONFIRMED_TEMPLATE_LANGUAGE,
        [{"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}],
    )


def _build_billing_reminder(
    action_url: Optional[str], metadata: Optional[dict[str, Any]]
) -> Optional[_TemplateSpec]:
    """Billing reminder: outstanding amount + secure pay deep link.

    The amount is a billing figure, not clinical data; the body carries no
    line-item detail, only the total balance and the link to the portal pay
    screen (no inline Razorpay link — the deep link inherits portal auth).
    """
    md = metadata or {}
    return (
        settings.WHATSAPP_BILLING_TEMPLATE_NAME,
        settings.WHATSAPP_BILLING_TEMPLATE_LANGUAGE,
        [
            {
                "type": "body",
                "parameters": [
                    {"type": "text", "text": md.get("amount_label") or "your account"},
                    {"type": "text", "text": _absolute_url(action_url)},
                ],
            }
        ],
    )


def _build_refill_reminder(
    action_url: Optional[str], metadata: Optional[dict[str, Any]]
) -> Optional[_TemplateSpec]:
    """Refill reminder: deep link ONLY — drug names are sensitive, never in body."""
    return (
        settings.WHATSAPP_REFILL_TEMPLATE_NAME,
        settings.WHATSAPP_REFILL_TEMPLATE_LANGUAGE,
        [{"type": "body", "parameters": [{"type": "text", "text": _absolute_url(action_url)}]}],
    )


def _build_pharmacy_ready(
    action_url: Optional[str], metadata: Optional[dict[str, Any]]
) -> Optional[_TemplateSpec]:
    """Pharmacy-ready: deep link ONLY — no drug names / quantities in the body."""
    return (
        settings.WHATSAPP_PHARMACY_READY_TEMPLATE_NAME,
        settings.WHATSAPP_PHARMACY_READY_TEMPLATE_LANGUAGE,
        [{"type": "body", "parameters": [{"type": "text", "text": _absolute_url(action_url)}]}],
    )


# Registry — the single source of truth for which events fan out to WhatsApp.
# ``critical_lab_value`` is intentionally absent (see module docstring). Adding
# a new outbound use case is adding one entry here. The first two are driven by
# the notification layer (create_notification); the last three by the sweep.
_EVENT_BUILDERS: dict[str, _Builder] = {
    NotificationEventType.lab_report_released.value: _build_report_ready,
    NotificationEventType.appointment_confirmed.value: _build_appointment_confirmed,
    EVENT_BILLING_REMINDER: _build_billing_reminder,
    EVENT_REFILL_REMINDER: _build_refill_reminder,
    EVENT_PHARMACY_READY: _build_pharmacy_ready,
}


def is_whatsapp_event(event_type: str) -> bool:
    """Whether this notification event type mirrors to WhatsApp (registry-gated)."""
    return event_type in _EVENT_BUILDERS


# ── Public entry point ───────────────────────────────────────────────────────


async def send_use_case(
    db: AsyncSession,
    *,
    patient: Patient,
    event_type: str,
    action_url: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> Optional[WhatsAppMessage]:
    """Send one registry-mapped use-case template to a known patient.

    The shared core for both entry points — the notification-driven
    :func:`dispatch_for_event` and the sweep-driven
    ``whatsapp_outbound_sweep_service`` (which already holds the ``Patient``).
    Never raises (best-effort — see the module docstring).

    Returns the outbound :class:`WhatsAppMessage` on a successful send, or
    ``None`` for every no-send path: an unmapped event type, a patient with no
    contactable WhatsApp number, an explicit opt-out on file, or any send
    failure.
    """
    builder = _EVENT_BUILDERS.get(event_type)
    if builder is None:
        return None

    try:
        wa_id = await resolve_wa_id(db, patient)
        if wa_id is None:
            return None  # no contactable WhatsApp number on file

        if await has_opted_out(db, patient.id):
            return None  # explicit STOP on file — never push

        spec = builder(action_url, metadata)
        if spec is None:
            return None
        template_name, language, components = spec

        msg = await whatsapp_service.send_template(
            db, wa_id, template_name, language=language, components=components
        )
        # Link the send back to the use case that triggered it — the audit
        # coverage Phase 6 verifies. ``send_template`` already committed the
        # message row; this adds the event-context row and commits it.
        _audit(
            db,
            action="whatsapp.outbound.sent",
            resource_id=msg.id,
            metadata={
                "event_type": event_type,
                "template": template_name,
                "wa_id_suffix": _redact(wa_id),
            },
        )
        await db.commit()
        log.info(
            "whatsapp_outbound_dispatched",
            event_type=event_type,
            template=template_name,
            wa_id_suffix=_redact(wa_id),
        )
        return msg
    except Exception as exc:  # noqa: BLE001 — best-effort; never break the caller
        log.warning(
            "whatsapp_outbound_dispatch_failed", event_type=event_type, error=str(exc)
        )
        return None


async def dispatch_for_event(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    event_type: str,
    action_url: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> Optional[WhatsAppMessage]:
    """Mirror one notification to WhatsApp if it is an eligible patient event.

    Called by ``notification_service.create_notification`` after the in-app
    row commits. Resolves the patient from the notification's ``user_id`` and
    delegates to :func:`send_use_case`. Registry-gated up front so a
    non-mirrored event (the common case) costs nothing. Never raises.
    """
    if event_type not in _EVENT_BUILDERS:
        return None  # not a WhatsApp-mirrored event — the common case, zero cost

    patient = (
        await db.execute(select(Patient).where(Patient.user_id == user_id))
    ).scalars().first()
    if patient is None:
        return None  # notification target isn't a patient (e.g. a doctor/staff user)

    return await send_use_case(
        db, patient=patient, event_type=event_type, action_url=action_url, metadata=metadata
    )
