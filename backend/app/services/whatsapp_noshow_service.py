"""No-show prevention engine (Aria-on-WhatsApp Phase 3 — the core ask).

Runs a T-2h send / T-30m nudge / T-15m escalate reminder cycle over every
upcoming OPD-token and Teleconsult appointment, driven by
``tasks.whatsapp_reminders``'s 15-minute scheduler tick:

    T-2h   send a pre-approved Quick-Reply template ("Yes/हाँ" · "No/नहीं")
    T-30m  best-effort free-text nudge if still unanswered
    T-15m  escalate to Front Desk if still unanswered — the one step that
           may never be silently skipped (see below)

Idempotency
-----------
Driven by the *existence and status* of a :class:`WhatsAppNoShowCheck` row,
not narrow time windows — an absent row is the scheduler's "not yet
checked" signal; once a row exists, every later step reads its ``status``.
This is deliberately more robust to a delayed/missed scheduler tick than a
tight per-minute window would be: a check still gets resolved correctly
several ticks late, just later than ideal, rather than being silently
skipped forever.

"Never silent auto-cancel" (per the implementation plan — mandatory for all
specialties in this MVP)
-------------------------------------------------------------------------
An unclear or absent reply NEVER cancels the appointment automatically. It
only ever escalates to a human Front Desk review (:func:`_notify_front_desk`).
Escalation is a hand-off, not a dead end — a clear reply that arrives even
after escalation still resolves the check (:func:`handle_inbound_reply`);
``confirmed``/``declined`` are the only two terminal statuses. The escalate
step's eligibility window (:func:`_eligible_for_escalate`) deliberately has
no lower time bound so a badly-delayed scheduler tick still escalates
immediately instead of finding the window already "closed".

Rule-based reply classifier (the plan's named top risk)
---------------------------------------------------------
:func:`classify_reply` uses exact full-normalized-phrase matching ONLY,
never substring/fuzzy matching — so a qualified reply like "haan thoda late
ho jaunga" (the plan's own adversarial example: "yes, but I'll be a little
late") correctly falls to "ambiguous" rather than a false-positive
"confirm". Trading recall for precision is intentional: an "ambiguous"
classification is always safe, because the escalate step above guarantees a
human reviews it regardless.

Cold outbound consent (a deliberate deviation, flagged like Phase 2's own)
----------------------------------------------------------------------------
The T-2h send is necessarily a *cold* push — Phase 2's ``whatsapp_optin``
consent is only captured on a patient's first INBOUND message
(``whatsapp_identity_service``), so requiring an active opt-in here would
mean the reminder could never fire for a patient who hasn't already
messaged Aria. Instead, :func:`_has_opted_out` only blocks a send when a
patient has *explicitly* withdrawn (sent STOP) — mirroring how the existing
SMS/in-app appointment reminders already send without any separate opt-in
gate. This is a product judgment call, not a settled requirement (the same
caveat Phase 2 names for its own implicit-consent-on-link decision). A
contact who sends STOP without ever having a ``WhatsAppLink`` row is a known
gap inherited from Phase 2's STOP handler (it only withdraws consent for
patients currently linked to the replying ``wa_id``); fixing that is Phase 2
scope, not patched here.

DPDP: like Phase 1/2, raw ``wa_id`` values are redacted to a last-4-digit
suffix before they reach a log line, and every status transition writes its
own ``audit_logs`` row with ``user_id=None`` (no authenticated actor on a
webhook delivery or a scheduler tick).
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.audit_log import AuditLog
from app.models.consent import Consent
from app.models.doctor import Doctor
from app.models.notification import NotificationEventType
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.models.whatsapp_link import WhatsAppLink
from app.models.whatsapp_noshow_check import WhatsAppNoShowCheck, WhatsAppNoShowStatus
from app.schemas.whatsapp import WhatsAppInboundMessage
from app.services import appointment_service, notification_service, whatsapp_service

log = structlog.get_logger()

# Statuses a reply can still resolve. Escalating to Front Desk is a hand-off,
# not a dead end — see the module docstring.
_NON_TERMINAL_STATUSES = (
    WhatsAppNoShowStatus.sent,
    WhatsAppNoShowStatus.nudged,
    WhatsAppNoShowStatus.escalated,
)
# Appointment statuses that still represent an upcoming, not-yet-resolved
# visit — mirrors booking_guard._ACTIVE minus in_consultation (a patient
# already being seen is by definition not a no-show candidate).
_ACTIVE_APPOINTMENT_STATUSES = (AppointmentStatus.confirmed, AppointmentStatus.waiting)

# Must match whatsapp_identity_service._OPTIN_PURPOSE — same Consent row,
# read here instead of mutated.
_OPTIN_PURPOSE = "whatsapp_optin"

_CONFIRM_BUTTON_TEXT = "Yes / हाँ"
_DECLINE_BUTTON_TEXT = "No / नहीं"


# ── Rule-based reply classifier ─────────────────────────────────────────────


def _normalize(text: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace — Unicode-aware.

    ``\\w``/``\\s`` are Unicode-aware in Python's ``re``, so Devanagari
    characters survive while punctuation (including the ``/`` in the button
    labels) and stray symbols are dropped. Exact-match classification below
    depends on this being a stable, deterministic key.
    """
    stripped = re.sub(r"[^\w\s]", "", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", stripped).strip().lower()


_CONFIRM_PHRASES = {
    _normalize(_CONFIRM_BUTTON_TEXT),
    "yes", "y", "ok", "okay", "confirm", "confirmed",
    "haan", "han", "ha", "haanji", "haan ji", "g haan",
}
_DECLINE_PHRASES = {
    _normalize(_DECLINE_BUTTON_TEXT),
    "no", "n", "cancel", "not coming",
    "nahi", "nahin", "nahi ji", "cancel kar do",
}


def classify_reply(text: str | None) -> str:
    """Classify a reply as ``"confirm"`` / ``"decline"`` / ``"ambiguous"``.

    Exact full-normalized-phrase match only — see the module docstring for
    why this trades recall for precision on purpose.
    """
    if not text:
        return "ambiguous"
    normalized = _normalize(text)
    if normalized in _CONFIRM_PHRASES:
        return "confirm"
    if normalized in _DECLINE_PHRASES:
        return "decline"
    return "ambiguous"


# ── Small helpers ────────────────────────────────────────────────────────────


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

    ``user_id`` is always ``None`` — these mutations run from a webhook
    delivery or a scheduler tick, never an authenticated request, the same
    actorless pattern Phase 1/2 use.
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


def _scheduled_at(appt: Appointment) -> datetime:
    """The appointment's comparable instant, and its display wall-clock time.

    OPD ``estimated_visit_time`` is already a tz-aware ``DateTime(timezone=True)``
    column set relative to ``datetime.now(timezone.utc)`` by
    ``doctor_queue_service`` — used directly when present. Teleconsult (and
    any OPD row before its first queue-position computation) falls back to
    ``appointment_date`` + ``appointment_time`` combined as UTC — the same
    single-timezone-as-UTC simplification used app-wide, not a real IST
    conversion. Either way the wall-clock hour/minute is the real local
    value, so ``.strftime(...)`` on the result is always safe to show a
    patient with no further conversion.
    """
    if appt.estimated_visit_time is not None:
        return appt.estimated_visit_time
    return datetime.combine(appt.appointment_date, appt.appointment_time, tzinfo=timezone.utc)


def _eligible_for_send(scheduled_at: datetime, now: datetime) -> bool:
    """True once ``scheduled_at`` is within the next ``SEND_LEAD_MINUTES``.

    Time-bound on both sides (unlike escalate) — a check must never be
    created for an appointment that has already passed, since the whole
    point is a *forward-looking* "will you make it" prompt.
    """
    lead = timedelta(minutes=settings.WHATSAPP_NOSHOW_SEND_LEAD_MINUTES)
    return now < scheduled_at <= now + lead


def _eligible_for_nudge(scheduled_at: datetime, now: datetime) -> bool:
    """True once ``scheduled_at`` is within the next ``NUDGE_LEAD_MINUTES``."""
    lead = timedelta(minutes=settings.WHATSAPP_NOSHOW_NUDGE_LEAD_MINUTES)
    return now < scheduled_at <= now + lead


def _eligible_for_escalate(scheduled_at: datetime, now: datetime) -> bool:
    """True once ``scheduled_at`` is at most ``ESCALATE_LEAD_MINUTES`` away.

    Deliberately has no lower bound (unlike send/nudge) — a scheduler tick
    delayed past the appointment's actual time must still escalate
    immediately rather than being gated by an already-closed window. See the
    module docstring's "never silent auto-cancel" note.
    """
    lead = timedelta(minutes=settings.WHATSAPP_NOSHOW_ESCALATE_LEAD_MINUTES)
    return scheduled_at <= now + lead


def _to_wa_id(mobile: str) -> str:
    """Best-effort inverse of ``whatsapp_identity_service._to_mobile_format``.

    ``User.mobile`` is a bare 10-digit string; Meta's ``wa_id`` is
    digits-only with country code. Only prepends ``"91"`` for a clean
    10-digit number — anything else is passed through unchanged rather than
    guessing, the same conservative stance the original helper takes.
    """
    digits = mobile.strip()
    if len(digits) == 10 and digits.isdigit():
        return f"91{digits}"
    return digits


async def _resolve_wa_id(db: AsyncSession, patient: Patient) -> Optional[str]:
    """Best-effort outbound contact number for a no-show check.

    Prefers an already-established :class:`WhatsAppLink` (a confirmed-working
    WhatsApp contact from a prior Phase 2 inbound interaction) over a guess,
    since a patient's WhatsApp number does not always match their registered
    booking mobile — wrong-number sends are the top risk this whole
    programme names. Falls back to deriving one from the booking mobile for
    the common case: a patient who has never messaged Aria before this cold
    reminder. Returns ``None`` when neither source yields a number (e.g. a
    caregiver dependent with no ``user_id`` of their own).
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


async def _has_opted_out(db: AsyncSession, patient_id: uuid.UUID) -> bool:
    """Whether this patient explicitly withdrew WhatsApp consent (sent STOP).

    Deliberately NOT the inverse of "is opted in" — see the module
    docstring's "cold outbound consent" note for why this checks specifically
    for an explicit withdrawal (``is_active=False``) rather than requiring an
    active opt-in that a fresh, never-messaged contact cannot yet have.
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


# ── T-2h send / T-30m nudge / T-15m escalate ────────────────────────────────


async def _send_check(db: AsyncSession, appt: Appointment, now: datetime) -> bool:
    """Send the T-2h Quick-Reply template and create the tracking row.

    The tracking row is created (and committed) even if the Meta send call
    itself fails — deliberately. The row's existence is what the escalate
    step's "never silent auto-cancel" guarantee depends on; if a row were
    only created on send *success*, a persistently-misconfigured template
    (e.g. an unapproved name) would silently skip every affected appointment
    forever instead of still reaching a human at T-15m. Returns ``True`` iff
    a row was created this call.
    """
    existing = (
        await db.execute(
            select(WhatsAppNoShowCheck).where(WhatsAppNoShowCheck.appointment_id == appt.id)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return False  # idempotency key already claimed

    scheduled_at = _scheduled_at(appt)
    if not _eligible_for_send(scheduled_at, now):
        return False

    patient = await db.get(Patient, appt.patient_id)
    if patient is None:
        return False

    wa_id = await _resolve_wa_id(db, patient)
    if wa_id is None:
        return False  # no contactable WhatsApp number on file

    if await _has_opted_out(db, patient.id):
        return False  # explicit STOP on file — never push

    doctor = await db.get(Doctor, appt.doctor_id)
    doctor_name = doctor.full_name if doctor is not None else "your doctor"
    time_label = scheduled_at.strftime("%I:%M %p")

    check = WhatsAppNoShowCheck(
        appointment_id=appt.id,
        patient_id=appt.patient_id,
        wa_id=wa_id,
        status=WhatsAppNoShowStatus.sent,
        sent_at=now,
    )
    db.add(check)
    await db.flush()
    _audit(
        db,
        action="whatsapp.noshow.sent",
        resource_type="whatsapp_noshow_check",
        resource_id=check.id,
        metadata={"appointment_id": str(appt.id), "wa_id_suffix": _redact(wa_id)},
    )

    try:
        await whatsapp_service.send_template(
            db,
            wa_id,
            settings.WHATSAPP_NOSHOW_TEMPLATE_NAME,
            language=settings.WHATSAPP_NOSHOW_TEMPLATE_LANGUAGE,
            components=[
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": doctor_name},
                        {"type": "text", "text": time_label},
                    ],
                }
            ],
        )
    except Exception as exc:  # noqa: BLE001 — the row must still be committed
        log.warning(
            "whatsapp_noshow_send_failed", appointment_id=str(appt.id), error=str(exc)
        )

    await db.commit()
    log.info("whatsapp_noshow_sent", appointment_id=str(appt.id), wa_id_suffix=_redact(wa_id))
    return True


async def _nudge_check(
    db: AsyncSession, check: WhatsAppNoShowCheck, appt: Appointment, now: datetime
) -> None:
    """T-30m best-effort free-text nudge.

    ``whatsapp_service.send_text`` only works inside Meta's 24h
    customer-service session window, which opens on an inbound message FROM
    the patient — our own T-2h template send does not open it. A patient who
    hasn't replied yet will likely make this call fail; that's accepted as
    best-effort (the row's status still advances to ``nudged`` regardless,
    so the cycle keeps moving), never escalated to an exception that would
    interrupt the sweep. The T-15m escalate step, not this nudge, is the real
    backstop.
    """
    try:
        await whatsapp_service.send_text(
            db,
            check.wa_id,
            "Reminder: please confirm your upcoming appointment — reply "
            "Yes/हाँ or No/नहीं.\n(If you already replied, please ignore this message.)",
        )
    except Exception as exc:  # noqa: BLE001 — best-effort only
        log.info(
            "whatsapp_noshow_nudge_send_failed", appointment_id=str(appt.id), error=str(exc)
        )

    check.status = WhatsAppNoShowStatus.nudged
    check.nudged_at = now
    _audit(
        db,
        action="whatsapp.noshow.nudged",
        resource_type="whatsapp_noshow_check",
        resource_id=check.id,
        metadata={"appointment_id": str(appt.id)},
    )
    await db.commit()
    log.info("whatsapp_noshow_nudged", appointment_id=str(appt.id))


async def _notify_front_desk(db: AsyncSession, appt: Appointment) -> None:
    """Broadcast an in-app alert to every front-desk user (add-without-commit).

    No ``hospital_id`` exists on ``User``, so this can't be scoped to the
    appointment's own hospital — broadcasting to every ``front_desk`` account
    is the accepted MVP trade-off (mirrors the HR-alerts precedent of a
    per-feature ``NotificationEventType`` member, not the generic
    ``"general"`` one).
    """
    patient = await db.get(Patient, appt.patient_id)
    doctor = await db.get(Doctor, appt.doctor_id)
    patient_name = patient.full_name if patient is not None else "A patient"
    doctor_name = doctor.full_name if doctor is not None else "their doctor"

    staff = (
        await db.execute(select(User).where(User.role == UserRole.front_desk))
    ).scalars().all()
    for user in staff:
        notification_service.enqueue_notification(
            db,
            user_id=user.id,
            event_type=NotificationEventType.whatsapp_noshow_escalated.value,
            title_en="No-show check unresolved",
            title_hi="नो-शो जांच अनसुलझी",
            message_en=(
                f"{patient_name}'s appointment with Dr. {doctor_name} needs a "
                "confirmation call — no clear WhatsApp reply received."
            ),
            message_hi=(
                f"{patient_name} की Dr. {doctor_name} के साथ नियुक्ति हेतु पुष्टि कॉल "
                "आवश्यक है — WhatsApp पर कोई स्पष्ट उत्तर नहीं मिला।"
            ),
            action_url="/frontdesk",
            metadata={"appointment_id": str(appt.id), "patient_id": str(appt.patient_id)},
        )


async def _escalate_check(
    db: AsyncSession, check: WhatsAppNoShowCheck, appt: Appointment, now: datetime
) -> None:
    """T-15m escalation — the cycle's mandatory backstop. See module docstring."""
    check.status = WhatsAppNoShowStatus.escalated
    check.escalated_at = now
    _audit(
        db,
        action="whatsapp.noshow.escalated",
        resource_type="whatsapp_noshow_check",
        resource_id=check.id,
        metadata={"appointment_id": str(appt.id)},
    )
    await _notify_front_desk(db, appt)
    await db.commit()
    log.info("whatsapp_noshow_escalated", appointment_id=str(appt.id))


async def run_reminder_sweep(db: AsyncSession) -> dict[str, int]:
    """Run one pass of the T-2h send / T-30m nudge / T-15m escalate cycle.

    Called every 15 minutes by ``tasks.whatsapp_reminders``. Each row is
    wrapped in its own try/except/rollback so one bad appointment never
    blocks the rest of the sweep — mirrors the webhook router's per-message
    isolation.
    """
    now = _now()
    counts = {"sent": 0, "nudged": 0, "escalated": 0}

    candidates = (
        await db.execute(
            select(Appointment).where(
                Appointment.status.in_(_ACTIVE_APPOINTMENT_STATUSES),
                Appointment.type != AppointmentType.emergency,
                Appointment.is_walk_in.is_(False),
                ~(
                    select(WhatsAppNoShowCheck.id)
                    .where(WhatsAppNoShowCheck.appointment_id == Appointment.id)
                    .exists()
                ),
            )
        )
    ).scalars().all()
    for appt in candidates:
        try:
            if await _send_check(db, appt, now):
                counts["sent"] += 1
        except Exception:
            await db.rollback()
            log.exception("whatsapp_noshow_send_check_failed", appointment_id=str(appt.id))

    pending = (
        await db.execute(
            select(WhatsAppNoShowCheck, Appointment)
            .join(Appointment, Appointment.id == WhatsAppNoShowCheck.appointment_id)
            .where(WhatsAppNoShowCheck.status.in_(_NON_TERMINAL_STATUSES))
        )
    ).all()
    for check, appt in pending:
        if appt.status not in _ACTIVE_APPOINTMENT_STATUSES:
            # Resolved through a different path already (checked in, doctor
            # marked complete/no_show, cancelled some other way) — nothing
            # for the WhatsApp cycle to do.
            continue
        try:
            scheduled_at = _scheduled_at(appt)
            if check.status != WhatsAppNoShowStatus.nudged and _eligible_for_escalate(
                scheduled_at, now
            ):
                await _escalate_check(db, check, appt, now)
                counts["escalated"] += 1
            elif check.status == WhatsAppNoShowStatus.sent and _eligible_for_nudge(
                scheduled_at, now
            ):
                await _nudge_check(db, check, appt, now)
                counts["nudged"] += 1
            elif check.status == WhatsAppNoShowStatus.nudged and _eligible_for_escalate(
                scheduled_at, now
            ):
                await _escalate_check(db, check, appt, now)
                counts["escalated"] += 1
        except Exception:
            await db.rollback()
            log.exception(
                "whatsapp_noshow_pending_check_failed", appointment_id=str(appt.id)
            )

    return counts


# ── Inbound reply handling ──────────────────────────────────────────────────


async def _confirm_check(
    db: AsyncSession, check: WhatsAppNoShowCheck, now: datetime, source: str
) -> None:
    check.status = WhatsAppNoShowStatus.confirmed
    check.decided_at = now
    check.decision_source = source
    _audit(
        db,
        action="whatsapp.noshow.confirmed",
        resource_type="whatsapp_noshow_check",
        resource_id=check.id,
        metadata={"appointment_id": str(check.appointment_id), "decision_source": source},
    )
    await db.commit()
    log.info(
        "whatsapp_noshow_confirmed",
        appointment_id=str(check.appointment_id),
        decision_source=source,
    )
    try:
        await whatsapp_service.send_text(
            db,
            check.wa_id,
            "Thank you for confirming! See you at your appointment.\n"
            "पुष्टि के लिए धन्यवाद! आपकी नियुक्ति पर मिलते हैं।",
        )
    except Exception as exc:  # noqa: BLE001 — the decision is already saved
        log.info(
            "whatsapp_noshow_confirm_ack_failed",
            appointment_id=str(check.appointment_id),
            error=str(exc),
        )


async def _decline_check(
    db: AsyncSession, check: WhatsAppNoShowCheck, now: datetime, source: str
) -> None:
    check.status = WhatsAppNoShowStatus.declined
    check.decided_at = now
    check.decision_source = source
    _audit(
        db,
        action="whatsapp.noshow.declined",
        resource_type="whatsapp_noshow_check",
        resource_id=check.id,
        metadata={"appointment_id": str(check.appointment_id), "decision_source": source},
    )
    try:
        # Commits internally on success — no redundant commit needed here.
        await appointment_service.cancel_appointment(
            check.appointment_id, "patient_declined_whatsapp", db
        )
    except Exception:
        log.exception(
            "whatsapp_noshow_decline_cancel_failed",
            appointment_id=str(check.appointment_id),
        )
        await db.commit()  # still persist the decline decision
        return

    log.info(
        "whatsapp_noshow_declined",
        appointment_id=str(check.appointment_id),
        decision_source=source,
    )
    try:
        await whatsapp_service.send_text(
            db,
            check.wa_id,
            "Your appointment has been cancelled as requested. Get well soon!\n"
            "आपकी नियुक्ति अनुरोध अनुसार रद्द कर दी गई है। शीघ्र स्वस्थ हों!",
        )
    except Exception as exc:  # noqa: BLE001 — the cancellation already happened
        log.info(
            "whatsapp_noshow_decline_ack_failed",
            appointment_id=str(check.appointment_id),
            error=str(exc),
        )


async def handle_inbound_reply(db: AsyncSession, message: WhatsAppInboundMessage) -> bool:
    """Route one inbound message to a pending no-show check, if it is one.

    Called by the webhook router for every inbound message, the same
    fire-and-forget shape as
    ``whatsapp_identity_service.handle_inbound_identity`` — never raises
    (the router's per-message try/except handles that).

    Only checks still in a non-terminal status are considered
    (:data:`_NON_TERMINAL_STATUSES`) — see the model docstring for why a
    reply arriving even after escalation still resolves the check rather
    than being ignored.

    Returns:
        ``True`` when this reply was consumed by the no-show flow — a
        confirm/decline decision was recorded, or the reply matched more
        than one pending check and is deliberately left ambiguous — so the
        router must not also route it to Phase 4's Aria adapter. ``False``
        when there was no pending check at all, or exactly one pending check
        whose reply didn't match an exact confirm/decline phrase: Aria still
        gets a turn rather than leaving the patient with silence.
    """
    wa_id = message.from_
    pending = (
        await db.execute(
            select(WhatsAppNoShowCheck).where(
                WhatsAppNoShowCheck.wa_id == wa_id,
                WhatsAppNoShowCheck.status.in_(_NON_TERMINAL_STATUSES),
            )
        )
    ).scalars().all()
    if not pending:
        return False  # not a no-show reply — Phase 4's Aria adapter may still want it

    if len(pending) > 1:
        # More than one appointment awaiting a decision under this number.
        # Never guess which one a bare "yes"/"no" refers to — leave both
        # open; each still resolves independently via its own scheduled
        # escalation. Not in the implementation plan's effort budget to
        # build a disambiguation UX for this edge case. Still claimed (not
        # handed to Aria) — the reply is domain-matched to a no-show
        # context, just one this flow can't resolve on its own.
        log.warning(
            "whatsapp_noshow_reply_ambiguous_target",
            wa_id_suffix=_redact(wa_id),
            pending_count=len(pending),
        )
        return True

    check = pending[0]
    now = _now()

    button = message.button
    if message.type == "button" and button is not None and button.text:
        decision = classify_reply(button.text)
        source = "button"
    else:
        decision = classify_reply(message.extract_text())
        source = "free_text"

    if decision == "confirm":
        await _confirm_check(db, check, now, source)
        return True
    elif decision == "decline":
        await _decline_check(db, check, now, source)
        return True
    else:
        # Ambiguous — deliberately not escalated immediately here. The
        # scheduled T-15m escalate step (run_reminder_sweep) is the single
        # guaranteed backstop; an early ambiguous reply just leaves the
        # check exactly as it was. Returning False lets Aria attempt a
        # contextual reply instead of leaving the patient with silence.
        log.info(
            "whatsapp_noshow_reply_ambiguous", appointment_id=str(check.appointment_id)
        )
        return False
