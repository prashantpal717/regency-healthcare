"""Service layer for the Caregiver subsystem.

Responsibilities
----------------
* Idempotently create a :class:`CaregiverProfile` on first use.
* Create / fetch the underlying :class:`Patient` row that represents a
  dependent (re-uses the existing patient table per the architecture
  decision logged in Architecture.md §19).
* Manage :class:`CaregiverRelationship` lifecycle — pending_consent →
  active → revoked/expired.
* OTP generation, verification, expiry. In dev mode the OTP is also
  surfaced in the API response and logged to stdout so QA can complete
  the flow without an SMS gateway.
* Centralised audit-log writer.

No FastAPI imports here — the router layer threads `Request` data
(IP, user agent) into the service via dependency-injected kwargs so
this module stays testable in isolation.
"""

from __future__ import annotations

import asyncio
import random
import secrets
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

import structlog
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.caregiver import (
    CAREGIVER_AGREEMENT_VERSION,
    DEFAULT_PERMISSIONS,
    CaregiverAuditLog,
    CaregiverProfile,
    CaregiverRelationship,
    CaregiverRelationshipType,
    DependentLinkedDevice,
    DeviceType,
    RelationshipStatus,
)
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.schemas.caregiver import (
    ActiveContextResponse,
    AddDependentRequest,
    AddDependentResponse,
    ConsentOtpResponse,
    DependentDetails,
    DependentProfileUpdate,
    DependentSummary,
    PermissionFlags,
    RelationshipMutationResponse,
)
from app.schemas.patient import DPDP_POLICY_VERSION


log = structlog.get_logger()


# ── OTP cache (in-memory; swap for Redis in prod) ────────────────────────
#
# Keyed by (relationship_id, phone_number) so adding the same OTP to a
# second relationship doesn't accidentally satisfy the first one. Stores
# the 6-digit code + expiry timestamp. Lock ensures concurrent verify
# calls don't race on the same key.

@dataclass
class _OtpRecord:
    code: str
    expires_at: datetime


_OTP_CACHE: dict[tuple[str, str], _OtpRecord] = {}
_OTP_LOCK = asyncio.Lock()
_OTP_TTL_SECONDS = 300  # 5 minutes


def _generate_otp() -> str:
    """6-digit zero-padded OTP. Uses ``secrets`` for entropy."""
    return f"{secrets.randbelow(1_000_000):06d}"


def _mask_phone(p: str | None) -> str | None:
    """Render a phone number as ``98XXXXXX25`` for display in logs / UI."""
    if not p:
        return None
    digits = "".join(ch for ch in p if ch.isdigit())
    if len(digits) < 4:
        return digits
    return digits[:2] + "X" * (len(digits) - 4) + digits[-2:]


# ── CaregiverProfile lifecycle ──────────────────────────────────────────


async def get_or_create_caregiver_profile(
    user_id: UUID, db: AsyncSession,
) -> CaregiverProfile:
    """Idempotent: returns the existing profile or creates one.

    Per the spec (§6.1), the profile is created lazily on first
    "Manage a Dependent" click. The agreement-version pin lets us
    later prove which copy of the agreement text the user saw.
    """
    existing = (
        await db.execute(select(CaregiverProfile).where(CaregiverProfile.user_id == user_id))
    ).scalar_one_or_none()
    if existing:
        return existing

    profile = CaregiverProfile(
        user_id=user_id,
        is_caregiver=True,
        caregiver_verified=True,
        caregiver_verified_at=datetime.now(timezone.utc),
        max_dependents_allowed=5,
        agreement_version=CAREGIVER_AGREEMENT_VERSION,
    )
    db.add(profile)
    await db.flush()
    await db.commit()
    await db.refresh(profile)
    log.info("caregiver_profile_created", user_id=str(user_id))
    return profile


async def _active_dependent_count(profile_id: UUID, db: AsyncSession) -> int:
    """Count of relationships in ``active`` status — used for the ceiling."""
    return int(
        await db.scalar(
            select(func.count(CaregiverRelationship.id)).where(
                CaregiverRelationship.caregiver_profile_id == profile_id,
                CaregiverRelationship.status == RelationshipStatus.active.value,
            )
        ) or 0
    )


# ── Add dependent ────────────────────────────────────────────────────────


def _calc_age(dob: date) -> int:
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


async def add_dependent(
    *,
    caregiver_user_id: UUID,
    payload: AddDependentRequest,
    db: AsyncSession,
) -> AddDependentResponse:
    """End-to-end "add a dependent" — creates Patient + relationship.

    DPDP gates checked here:
      * Caregiver hasn't hit the dependent ceiling.
      * Relationship type matches the dependent's age (minor types
        require dependent age < 18; adult_child_of_elder + spouse +
        legal_guardian require ≥ 18).

    Returns the consent token so the frontend can immediately request
    the OTP for the dependent's phone (or route to admin review if the
    dependent has no phone).
    """
    profile = await get_or_create_caregiver_profile(caregiver_user_id, db)

    # Ceiling check — Architecture.md §19.3.
    if await _active_dependent_count(profile.id, db) >= profile.max_dependents_allowed:
        raise ValueError(
            f"Caregiver ceiling reached ({profile.max_dependents_allowed} active dependents).",
        )

    # Validate age vs relationship type — defence in depth alongside the
    # client-side guard in the wizard.
    age = _calc_age(payload.dependent.date_of_birth)
    rel_type = CaregiverRelationshipType(payload.relationship_type)
    if rel_type in (CaregiverRelationshipType.parent_of_minor,
                    CaregiverRelationshipType.guardian_of_minor) and age >= 18:
        raise ValueError("Minor relationship types require a dependent under 18.")
    if rel_type in (CaregiverRelationshipType.adult_child_of_elder,
                    CaregiverRelationshipType.spouse_caregiver,
                    CaregiverRelationshipType.legal_guardian) and age < 18:
        raise ValueError("Adult relationship types require a dependent aged 18 or older.")

    # Resolve (or create) the dependent's User row only when their phone is
    # both supplied AND distinct from every other user already in the system.
    #
    # CRITICAL: never reuse the caregiver's User row here, even when the
    # dependent's phone matches the caregiver's own mobile (common for
    # parent-of-minor adds, where the parent enters their own phone as the
    # contact). Reusing it would create two Patient rows sharing one
    # user_id, which violates the 1:1 user↔patient assumption baked into
    # ``auth_service`` (its ``select(Patient).where(user_id=…)`` lookups
    # use ``scalar_one_or_none()`` and would crash with
    # ``MultipleResultsFound`` on every subsequent OTP login).
    user: Optional[User] = None
    if payload.dependent.dependent_phone:
        existing_user = (
            await db.execute(
                select(User).where(User.mobile == payload.dependent.dependent_phone)
            )
        ).scalar_one_or_none()
        if existing_user is not None and existing_user.id != caregiver_user_id:
            # A genuinely separate adult dependent who already has their own
            # account — safe to attach their Patient row to that User.
            user = existing_user
        elif existing_user is None and payload.dependent.dependent_phone:
            # No prior account — mint a fresh User so the dependent can
            # eventually self-onboard. Only safe when the phone is *not*
            # the caregiver's (the ``elif`` shape guarantees that).
            user = User(
                mobile=payload.dependent.dependent_phone,
                role=UserRole.patient, is_active=True,
            )
            db.add(user)
            await db.flush()
        # else: phone matches the caregiver's own User → leave user=None
        # so the dependent Patient stays orphaned-by-design. The caregiver
        # operates this dependent exclusively via the ``X-Acting-For``
        # context; no separate login is created.

    # Create the Patient row (reuses the canonical patient table per §19).
    from app.models.patient import Gender
    gender_enum = None
    try:
        gender_enum = Gender(payload.dependent.gender)
    except ValueError:
        pass

    # Tuck the dependent's phone into emergency_contact so it isn't lost
    # when ``user`` is None — the wizard captures it for a reason
    # (consent OTP delivery, future ABDM linking).
    emergency_contact: Optional[dict[str, Any]] = None
    if payload.dependent.dependent_phone:
        emergency_contact = {
            "phone": payload.dependent.dependent_phone,
            "relation": "dependent_phone",
        }

    patient = Patient(
        user_id=user.id if user else None,
        full_name=f"{payload.dependent.first_name.strip()} {payload.dependent.last_name.strip()}",
        date_of_birth=payload.dependent.date_of_birth,
        gender=gender_enum,
        blood_group=payload.dependent.blood_group,
        emergency_contact=emergency_contact,
        ai_health_score=75,
        ai_score_delta=0,
    )
    db.add(patient)
    await db.flush()

    # Permission preset per §5.2 — the table is the single source of truth.
    perms = DEFAULT_PERMISSIONS.get(rel_type, {})

    # Auto-expire parent_of_minor on the dependent's 18th birthday (§3.3).
    expires_at: Optional[datetime] = None
    if rel_type == CaregiverRelationshipType.parent_of_minor:
        eighteenth = payload.dependent.date_of_birth.replace(
            year=payload.dependent.date_of_birth.year + 18,
        )
        expires_at = datetime.combine(eighteenth, datetime.min.time(), tzinfo=timezone.utc)

    relationship = CaregiverRelationship(
        caregiver_profile_id=profile.id,
        dependent_patient_id=patient.id,
        relationship_type=rel_type.value,
        status=RelationshipStatus.pending_consent.value,
        consent_requested_at=datetime.now(timezone.utc),
        consent_token=secrets.token_urlsafe(32),
        consent_policy_version=DPDP_POLICY_VERSION,
        expires_at=expires_at,
        **perms,
    )
    db.add(relationship)
    await db.flush()
    await db.commit()
    await db.refresh(relationship)

    await write_audit(
        db=db,
        caregiver_user_id=caregiver_user_id,
        dependent_patient_id=patient.id,
        action="relationship.created",
        detail={"relationship_type": rel_type.value, "age": age},
    )

    return AddDependentResponse(
        relationship_id=relationship.id,
        patient_id=patient.id,
        status=RelationshipStatus.pending_consent.value,  # type: ignore[arg-type]
        consent_token=relationship.consent_token,
        requires_otp=bool(payload.dependent.dependent_phone),
        otp_target_phone=_mask_phone(payload.dependent.dependent_phone),
    )


# ── OTP consent ──────────────────────────────────────────────────────────


async def request_consent_otp(
    *, caregiver_user_id: UUID, relationship_id: UUID, db: AsyncSession,
) -> ConsentOtpResponse:
    """Generate + cache a 6-digit OTP and (in dev) return it in the
    response. Production builds would dispatch the SMS via the existing
    notification stub instead of returning the code.
    """
    rel = await _load_relationship_for_caregiver(relationship_id, caregiver_user_id, db)
    if rel.status not in (RelationshipStatus.pending_consent.value,
                          RelationshipStatus.suspended.value):
        raise ValueError("OTP can only be requested for pending-consent relationships.")

    # Resolve the dependent's phone. Look in priority order:
    #   1. Patient.user.mobile — set only when the dependent owns their
    #      own User account (rare; usually adult-child/spouse adds).
    #   2. Patient.emergency_contact["phone"] — populated by
    #      ``add_dependent`` for every dependent who supplied a phone,
    #      regardless of whether they got a User row.
    dep = (
        await db.execute(select(Patient).where(Patient.id == rel.dependent_patient_id))
    ).scalar_one()
    phone: Optional[str] = None
    if dep.user_id:
        u = (await db.execute(select(User).where(User.id == dep.user_id))).scalar_one_or_none()
        phone = u.mobile if u else None
    if not phone and isinstance(dep.emergency_contact, dict):
        phone = dep.emergency_contact.get("phone")
    if not phone:
        raise ValueError("Dependent has no phone on file — admin-mediated consent required.")

    otp = _generate_otp()
    expires = datetime.now(timezone.utc) + timedelta(seconds=_OTP_TTL_SECONDS)
    async with _OTP_LOCK:
        _OTP_CACHE[(str(relationship_id), phone)] = _OtpRecord(otp, expires)

    log.info(
        "caregiver_consent_otp_generated",
        relationship_id=str(relationship_id),
        phone=_mask_phone(phone),
        ttl=_OTP_TTL_SECONDS,
    )

    return ConsentOtpResponse(
        sent=True,
        expires_in_seconds=_OTP_TTL_SECONDS,
        masked_phone=_mask_phone(phone),
        # Only leak the OTP in dev so MVP demos work end-to-end.
        dev_otp=otp if settings.APP_ENV == "development" else None,
    )


async def verify_consent_otp(
    *, caregiver_user_id: UUID, relationship_id: UUID, otp: str, ip: Optional[str], db: AsyncSession,
) -> RelationshipMutationResponse:
    """Verify the OTP and flip the relationship to ``active``.

    The OTP cache entry is single-use — verified or not, we delete it so
    a replay attack can't re-use the same code.
    """
    rel = await _load_relationship_for_caregiver(relationship_id, caregiver_user_id, db)
    dep = (
        await db.execute(select(Patient).where(Patient.id == rel.dependent_patient_id))
    ).scalar_one()
    user = (
        await db.execute(select(User).where(User.id == dep.user_id))
    ).scalar_one_or_none() if dep.user_id else None
    phone = user.mobile if user else None
    # Same fallback as request_consent_otp — dependents created by the
    # caregiver wizard typically have no User row, so the phone lives in
    # ``emergency_contact``.
    if not phone and isinstance(dep.emergency_contact, dict):
        phone = dep.emergency_contact.get("phone")
    if not phone:
        raise ValueError("Dependent phone unavailable.")

    key = (str(relationship_id), phone)
    async with _OTP_LOCK:
        record = _OTP_CACHE.pop(key, None)

    if record is None or record.expires_at < datetime.now(timezone.utc):
        raise ValueError("OTP expired — request a new code.")
    if record.code != otp.strip():
        raise ValueError("Invalid OTP.")

    rel.status = RelationshipStatus.active.value
    rel.consent_granted_at = datetime.now(timezone.utc)
    rel.consent_ip_address = ip
    rel.consent_method = "otp_dependent_phone"
    await db.commit()
    await db.refresh(rel)

    await write_audit(
        db=db,
        caregiver_user_id=caregiver_user_id,
        dependent_patient_id=rel.dependent_patient_id,
        action="consent.granted",
        detail={"method": "otp_dependent_phone"},
    )

    return RelationshipMutationResponse(
        relationship_id=rel.id,
        status=rel.status,  # type: ignore[arg-type]
    )


# ── List + get ──────────────────────────────────────────────────────────


async def list_dependents(
    caregiver_user_id: UUID, db: AsyncSession,
) -> list[DependentSummary]:
    profile = await get_or_create_caregiver_profile(caregiver_user_id, db)
    rows = (
        await db.execute(
            select(CaregiverRelationship, Patient)
            .join(Patient, Patient.id == CaregiverRelationship.dependent_patient_id)
            .where(CaregiverRelationship.caregiver_profile_id == profile.id)
            .order_by(desc(CaregiverRelationship.created_at))
        )
    ).all()

    out: list[DependentSummary] = []
    for rel, pat in rows:
        age = _calc_age(pat.date_of_birth) if pat.date_of_birth else None
        out.append(DependentSummary(
            patient_id=pat.id,
            relationship_id=rel.id,
            full_name=pat.full_name,
            age=age,
            gender=pat.gender.value if pat.gender else None,
            is_minor=bool(age is not None and age < 18),
            relationship_type=rel.relationship_type,                      # type: ignore[arg-type]
            status=rel.status,                                              # type: ignore[arg-type]
            permissions=_permissions_from_rel(rel),
            photo_initials="".join(s[0].upper() for s in pat.full_name.split()[:2]) or None,
        ))
    return out


async def get_dependent_details(
    caregiver_user_id: UUID, patient_id: UUID, db: AsyncSession,
) -> DependentDetails:
    rel, pat = await _load_active_relationship_by_patient(
        caregiver_user_id, patient_id, db,
    )
    age = _calc_age(pat.date_of_birth) if pat.date_of_birth else None
    return DependentDetails(
        patient_id=pat.id,
        relationship_id=rel.id,
        full_name=pat.full_name,
        date_of_birth=pat.date_of_birth,
        age=age,
        gender=pat.gender.value if pat.gender else None,
        blood_group=pat.blood_group,
        conditions=list(pat.conditions or []),
        allergies=list(pat.allergies or []),
        emergency_contact=pat.emergency_contact,
        address_line1=pat.address_line1, address_line2=pat.address_line2,
        landmark=pat.landmark, city=pat.city, district=pat.district,
        state=pat.state, country=pat.country, pincode=pat.pincode,
        relationship_type=rel.relationship_type,    # type: ignore[arg-type]
        status=rel.status,                           # type: ignore[arg-type]
        permissions=_permissions_from_rel(rel),
        consent_method=rel.consent_method,
        consent_granted_at=rel.consent_granted_at,
        expires_at=rel.expires_at,
    )


async def update_dependent_profile(
    *, caregiver_user_id: UUID, patient_id: UUID,
    payload: DependentProfileUpdate, db: AsyncSession,
) -> DependentDetails:
    rel, pat = await _load_active_relationship_by_patient(
        caregiver_user_id, patient_id, db,
        require_permission="can_update_profile",
    )
    diff: dict[str, dict[str, Any]] = {}
    for field, value in payload.model_dump(exclude_none=True).items():
        old = getattr(pat, field, None)
        if old != value:
            diff[field] = {"old": old, "new": value}
            setattr(pat, field, value)
    await db.commit()
    await db.refresh(pat)

    if diff:
        await write_audit(
            db=db,
            caregiver_user_id=caregiver_user_id,
            dependent_patient_id=pat.id,
            action="profile.update",
            detail={"diff": {k: {"old": str(v["old"]), "new": str(v["new"])} for k, v in diff.items()}},
        )
    return await get_dependent_details(caregiver_user_id, patient_id, db)


async def revoke_relationship(
    *, caregiver_user_id: UUID, relationship_id: UUID,
    reason: Optional[str], db: AsyncSession,
) -> RelationshipMutationResponse:
    rel = await _load_relationship_for_caregiver(relationship_id, caregiver_user_id, db)
    rel.status = RelationshipStatus.revoked.value
    rel.admin_notes = (rel.admin_notes or "") + f"\nRevoked by caregiver: {reason or '(no reason given)'}"
    await db.commit()
    await db.refresh(rel)
    await write_audit(
        db=db,
        caregiver_user_id=caregiver_user_id,
        dependent_patient_id=rel.dependent_patient_id,
        action="relationship.revoked",
        detail={"reason": reason or ""},
    )
    return RelationshipMutationResponse(
        relationship_id=rel.id,
        status=rel.status,   # type: ignore[arg-type]
    )


# ── Active context (session-side helper) ─────────────────────────────────


async def resolve_active_context(
    *, caregiver_user_id: UUID, dependent_patient_id: Optional[UUID],
    db: AsyncSession,
) -> ActiveContextResponse:
    """Used by the navbar to show the active context.

    Validates that the requested dependent is one the caregiver actually
    has an ACTIVE relationship with — protects against a tampered
    sessionStorage value granting unauthorised access.
    """
    if dependent_patient_id is None:
        return ActiveContextResponse(context_type="self", dependent_patient_id=None)

    rel, pat = await _load_active_relationship_by_patient(
        caregiver_user_id, dependent_patient_id, db,
    )
    return ActiveContextResponse(
        context_type="dependent",
        dependent_patient_id=pat.id,
        dependent_full_name=pat.full_name,
        permissions=_permissions_from_rel(rel),
    )


# ── Audit ───────────────────────────────────────────────────────────────


async def write_audit(
    *, db: AsyncSession,
    caregiver_user_id: Optional[UUID],
    dependent_patient_id: Optional[UUID],
    action: str,
    detail: dict[str, Any],
    ip: Optional[str] = None,
    user_agent: Optional[str] = None,
    session_id: Optional[str] = None,
) -> None:
    """Append-only audit row. Never raises — failure here must not
    bubble back to the caller because the user-visible operation has
    already succeeded. Logged at WARNING when it fails."""
    try:
        row = CaregiverAuditLog(
            caregiver_user_id=caregiver_user_id,
            dependent_patient_id=dependent_patient_id,
            action=action,
            action_detail=detail,
            ip_address=ip,
            user_agent=user_agent,
            session_id=session_id,
            timestamp=datetime.now(timezone.utc),
        )
        db.add(row)
        await db.commit()
    except Exception as exc:  # noqa: BLE001 — best-effort
        log.warning("caregiver_audit_write_failed", action=action, error=str(exc))


# ── Internal helpers ─────────────────────────────────────────────────────


def _permissions_from_rel(rel: CaregiverRelationship) -> PermissionFlags:
    return PermissionFlags(
        can_view_records=rel.can_view_records,
        can_book_appointments=rel.can_book_appointments,
        can_manage_medications=rel.can_manage_medications,
        can_manage_devices=rel.can_manage_devices,
        can_view_billing=rel.can_view_billing,
        can_download_reports=rel.can_download_reports,
        can_share_records=rel.can_share_records,
        can_update_profile=rel.can_update_profile,
        can_link_abha=rel.can_link_abha,
    )


async def _load_relationship_for_caregiver(
    relationship_id: UUID, caregiver_user_id: UUID, db: AsyncSession,
) -> CaregiverRelationship:
    rel = (
        await db.execute(
            select(CaregiverRelationship)
            .join(CaregiverProfile, CaregiverProfile.id == CaregiverRelationship.caregiver_profile_id)
            .where(CaregiverRelationship.id == relationship_id)
            .where(CaregiverProfile.user_id == caregiver_user_id)
        )
    ).scalar_one_or_none()
    if rel is None:
        raise ValueError("Relationship not found or not owned by you.")
    return rel


async def _load_active_relationship_by_patient(
    caregiver_user_id: UUID, patient_id: UUID, db: AsyncSession,
    require_permission: Optional[str] = None,
) -> tuple[CaregiverRelationship, Patient]:
    """Load the ACTIVE relationship for (caregiver, patient) — raises
    when missing OR when the optional permission flag is False.
    Centralises the policy used by every "act-on-dependent" endpoint.
    """
    row = (
        await db.execute(
            select(CaregiverRelationship, Patient)
            .join(CaregiverProfile, CaregiverProfile.id == CaregiverRelationship.caregiver_profile_id)
            .join(Patient, Patient.id == CaregiverRelationship.dependent_patient_id)
            .where(CaregiverProfile.user_id == caregiver_user_id)
            .where(CaregiverRelationship.dependent_patient_id == patient_id)
            .where(CaregiverRelationship.status == RelationshipStatus.active.value)
        )
    ).one_or_none()
    if row is None:
        raise PermissionError("No active caregiver relationship for this dependent.")
    rel, pat = row
    if require_permission and not getattr(rel, require_permission, False):
        raise PermissionError(f"Permission '{require_permission}' not granted.")
    return rel, pat
