"""WhatsApp attendant updates — IPD portal Phase 3, decision D6.

Sends admit-confirmation / transfer-notice / discharge-ready messages to
the admission's *attendant* contact (``Admission.attendant`` — captured at
admission with its own ``whatsapp_opt_in`` flag), not the patient's own
WhatsApp number. Separate plumbing from ``whatsapp_outbound_service``
because that module resolves a number from a :class:`Patient` (via
``WhatsAppLink``/``User.mobile``) — there is no such record for an
attendant, and no attendant-facing portal to deep-link into, so template
bodies carry ward/bed/admission-no logistics only, never a diagnosis.

Gated behind two independent switches, both must hold: the hospital-wide
``IPD_WHATSAPP_UPDATES_ENABLED`` flag, and the per-admission attendant
``whatsapp_opt_in`` consent captured at admission. Best-effort like every
other WhatsApp send in this codebase — a failure is logged and swallowed,
never raised, so a Meta outage can't block an admit/transfer/discharge.
"""

from __future__ import annotations

from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services import whatsapp_service

log = structlog.get_logger()


def _to_wa_id(mobile: str) -> str:
    """Best-effort bare 10-digit number → Meta ``wa_id`` (with country code).

    Mirrors ``whatsapp_outbound_service._to_wa_id`` / ``whatsapp_noshow_
    service._to_wa_id``: only prepend ``"91"`` for a clean 10-digit number,
    otherwise pass through unchanged rather than guessing.
    """
    digits = mobile.strip()
    if len(digits) == 10 and digits.isdigit():
        return f"91{digits}"
    return digits


def _redact(wa_id: str) -> str:
    if not wa_id or len(wa_id) <= 4:
        return "***"
    return f"...{wa_id[-4:]}"


async def _send(
    db: AsyncSession,
    *,
    attendant: dict[str, Any] | None,
    template_name: str,
    language: str,
    params: list[str],
    notice_type: str,
) -> None:
    if not settings.IPD_WHATSAPP_UPDATES_ENABLED or not settings.whatsapp_configured:
        return
    if not attendant or not attendant.get("whatsapp_opt_in") or not attendant.get("phone"):
        return

    wa_id = _to_wa_id(str(attendant["phone"]))
    try:
        await whatsapp_service.send_template(
            db,
            wa_id,
            template_name,
            language=language,
            components=[
                {"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}
            ],
        )
        log.info(
            "ipd_attendant_whatsapp_sent", notice_type=notice_type, wa_id_suffix=_redact(wa_id)
        )
    except Exception as exc:  # noqa: BLE001 — best-effort, never block the IPD action
        log.warning("ipd_attendant_whatsapp_failed", notice_type=notice_type, error=str(exc))


async def notify_admit_confirmed(
    db: AsyncSession, *, attendant: dict[str, Any] | None, admission_no: str | None,
    ward_name: str | None, bed_number: str | None,
) -> None:
    await _send(
        db,
        attendant=attendant,
        template_name=settings.WHATSAPP_IPD_ADMIT_TEMPLATE_NAME,
        language=settings.WHATSAPP_IPD_ADMIT_TEMPLATE_LANGUAGE,
        params=[
            admission_no or "—",
            ward_name or "—",
            bed_number or "—",
        ],
        notice_type="ipd_admit_confirmed",
    )


async def notify_transfer(
    db: AsyncSession, *, attendant: dict[str, Any] | None, admission_no: str | None,
    ward_name: str | None, bed_number: str | None,
) -> None:
    await _send(
        db,
        attendant=attendant,
        template_name=settings.WHATSAPP_IPD_TRANSFER_TEMPLATE_NAME,
        language=settings.WHATSAPP_IPD_TRANSFER_TEMPLATE_LANGUAGE,
        params=[
            admission_no or "—",
            ward_name or "—",
            bed_number or "—",
        ],
        notice_type="ipd_transfer",
    )


async def notify_discharge_ready(
    db: AsyncSession, *, attendant: dict[str, Any] | None, admission_no: str | None,
) -> None:
    await _send(
        db,
        attendant=attendant,
        template_name=settings.WHATSAPP_IPD_DISCHARGE_READY_TEMPLATE_NAME,
        language=settings.WHATSAPP_IPD_DISCHARGE_READY_TEMPLATE_LANGUAGE,
        params=[admission_no or "—"],
        notice_type="ipd_discharge_ready",
    )
