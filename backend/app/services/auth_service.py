"""Authentication business logic — OTP issuance, verification, and JWT minting.

This module is the only place that:
    - Generates / validates OTPs against Redis.
    - Mints access and refresh JWTs.
    - Auto-provisions a :class:`Patient` profile on first sign-in.
    - Maintains the refresh-token allow-list and blacklist.

The :mod:`app.routers.auth` router is a thin wrapper that translates these
service calls into HTTP responses. Keep all token-shape decisions and Redis
key conventions here so they can be audited in one place.

Redis keys
----------
================================  ====================================
Key                               Meaning
================================  ====================================
``otp:{mobile}``                  Pending OTP for that mobile (TTL 5m)
``pwreset_otp:{mobile}``           Pending password-reset OTP (TTL 5m) — separate
                                   namespace so a login OTP can't be replayed here
``pwreset_token:{token}``          Single-use reset token → mobile (TTL 10m)
``refresh:{token}``               Allow-listed refresh token → user_id
``blacklist:{token}``             Revoked refresh token (TTL = remaining lifetime)
================================  ====================================
"""

from __future__ import annotations

import random
import secrets
import string
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

import bcrypt
import structlog
from jose import JWTError, jwt  # noqa: F401  (kept for typing/import-graph stability)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.patient import Gender, Patient
from app.models.user import User, UserRole
from app.schemas.auth import TokenResponse
from app.services.demo_profile_guard import assert_mobile_not_protected

log = structlog.get_logger()

# Bcrypt has a hard 72-byte input limit. We truncate (a) for compatibility
# with the underlying crypto routine and (b) because passwords longer than
# 72 bytes provide no extra security beyond the truncated value. We use the
# `bcrypt` package directly rather than passlib because passlib 1.7.x is
# incompatible with bcrypt 4.x — the version pin would otherwise diverge
# from `requirements.txt`.
_BCRYPT_MAX = 72


def hash_password(plain: str) -> str:
    """Return a bcrypt hash of the given plaintext password (UTF-8)."""
    raw = plain.encode("utf-8")[:_BCRYPT_MAX]
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str | None) -> bool:
    """Constant-time bcrypt comparison. ``False`` when no hash is set."""
    if not hashed:
        return False
    try:
        return bcrypt.checkpw(plain.encode("utf-8")[:_BCRYPT_MAX], hashed.encode("utf-8"))
    except (ValueError, TypeError):
        # Malformed hash (e.g. legacy migration). Treat as authentication failure.
        return False


def _make_otp() -> str:
    """Return a 4-digit OTP. Always ``"1234"`` in development."""
    if settings.is_development:
        return "1234"
    return "".join(random.choices(string.digits, k=4))


async def send_otp(mobile: str, redis_client: object) -> dict:
    """Generate, store, and "deliver" a one-time password.

    The OTP lives in Redis under ``otp:{mobile}`` with a 300s TTL. In dev
    the value is printed to stdout (no SMS gateway). To plug in a real
    gateway, replace the ``print(...)`` line with an SMS provider call.

    Args:
        mobile: 10-digit Indian mobile number.
        redis_client: A Redis-compatible async client (real or in-memory
            fallback — see :mod:`app.redis_client`).

    Returns:
        ``{"message": "OTP sent", "expires_in": 300}`` — never the OTP itself.
    """
    otp = _make_otp()
    await redis_client.setex(f"otp:{mobile}", 300, otp)  # type: ignore[attr-defined]

    # Dev-only — replace with SMS provider integration in production.
    print(
        f"\n{'=' * 50}\n[OTP] Mobile: {mobile}  |  Code: {otp}  |  Expires: 5 min\n{'=' * 50}\n",
        flush=True,
    )
    log.info("otp_sent", mobile=mobile[-4:].rjust(len(mobile), "*"))
    return {"message": "OTP sent", "expires_in": 300}


async def verify_otp_only(mobile: str, otp: str, redis_client: object) -> bool:
    """Verify (and consume) a pending OTP **without** logging anyone in.

    Used to prove phone ownership for *guest* bookings (OPD token /
    Teleconsult slot) — we just need to confirm the number is valid, not
    issue a session. Deletes the OTP on a successful match so it can't be
    replayed. Returns ``True`` on match, ``False`` otherwise.
    """
    if not otp:
        return False
    stored: str | None = await redis_client.get(f"otp:{mobile}")  # type: ignore[attr-defined]
    if stored is None or stored != otp:
        return False
    await redis_client.delete(f"otp:{mobile}")  # type: ignore[attr-defined]
    return True


async def verify_otp(
    mobile: str, otp: str, redis_client: object, db: AsyncSession
) -> TokenResponse:
    """Consume a pending OTP and issue access + refresh JWTs.

    Auto-creates a ``User`` (role=patient) and matching ``Patient`` profile
    on first successful sign-in. Stamps ``users.last_login_at``. The OTP is
    deleted from Redis after a successful match — replay isn't possible.

    Args:
        mobile: Mobile that received the OTP.
        otp: 4-digit code submitted by the client.
        redis_client: Redis-compatible client.
        db: Active database session (caller must commit; this function does).

    Returns:
        :class:`TokenResponse` carrying access + refresh tokens, role, and
        the patient_id (when applicable).

    Raises:
        ValueError: Stored OTP doesn't match (wrong code or already
            expired). The router translates this into HTTP 401.
    """
    stored: str | None = await redis_client.get(f"otp:{mobile}")  # type: ignore[attr-defined]
    if stored != otp:
        raise ValueError("Invalid or expired OTP")
    await redis_client.delete(f"otp:{mobile}")  # type: ignore[attr-defined]

    # The two-step flow (password → OTP) requires the user to already exist.
    # Self-service registration happens via `register_patient`, not here.
    user = (
        await db.execute(select(User).where(User.mobile == mobile))
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        raise ValueError("No account found for this mobile. Please register first.")

    # ``.scalars().first()`` (NOT ``scalar_one_or_none``) — a single User can
    # legitimately own multiple Patient rows once the caregiver subsystem is in
    # play (the caller's own profile + any dependents whose phone number
    # happens to match the caller's). Ordering by ``created_at`` picks the
    # oldest, which is always the self-Patient because dependents are added
    # later. See ``caregiver_service.add_dependent`` for the prevention side.
    patient = (
        await db.execute(
            select(Patient)
            .where(Patient.user_id == user.id)
            .order_by(Patient.created_at.asc())
            .limit(1)
        )
    ).scalars().first()

    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()

    access_token = _create_access_token(user, patient)
    refresh_token = _create_refresh_token(user)

    # Allow-list the refresh token so /refresh and /logout can find it.
    await redis_client.setex(  # type: ignore[attr-defined]
        f"refresh:{refresh_token}",
        settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        str(user.id),
    )

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        patient_id=patient.id if patient else None,
        role=user.role.value,
    )


async def refresh_access_token(
    refresh_token: str, redis_client: object, db: AsyncSession
) -> TokenResponse:
    """Mint a new access token from a still-valid refresh token.

    Checks the blacklist first (revoked) and the allow-list second
    (unknown / expired). Both are Redis lookups — no DB hit unless those
    pass.

    Raises:
        ValueError: Token is revoked, unknown, expired, or its user no
            longer exists.
    """
    blacklisted = await redis_client.get(f"blacklist:{refresh_token}")  # type: ignore[attr-defined]
    if blacklisted:
        raise ValueError("Token has been revoked")

    user_id_str: str | None = await redis_client.get(f"refresh:{refresh_token}")  # type: ignore[attr-defined]
    if not user_id_str:
        raise ValueError("Invalid or expired refresh token")

    user = (
        await db.execute(select(User).where(User.id == UUID(user_id_str)))
    ).scalar_one_or_none()
    if not user:
        raise ValueError("User not found")

    # See OTP-verify comment above — pick the oldest Patient when caregiver
    # dependents share the user_id, so refreshed tokens always point at the
    # signed-in user's own profile.
    patient = (
        await db.execute(
            select(Patient)
            .where(Patient.user_id == user.id)
            .order_by(Patient.created_at.asc())
            .limit(1)
        )
    ).scalars().first()

    return TokenResponse(
        access_token=_create_access_token(user, patient),
        refresh_token=refresh_token,
        patient_id=patient.id if patient else None,
        role=user.role.value,
    )


async def logout(refresh_token: str, redis_client: object) -> None:
    """Revoke a refresh token: drop it from the allow-list and blacklist it.

    The blacklist entry's TTL matches what the token's remaining lifetime
    would have been, so memory use is bounded automatically.
    """
    await redis_client.delete(f"refresh:{refresh_token}")  # type: ignore[attr-defined]
    ttl = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400
    await redis_client.setex(f"blacklist:{refresh_token}", ttl, "1")  # type: ignore[attr-defined]


def decode_token(token: str) -> dict:
    """Decode a JWT (access or refresh) using the configured secret + algorithm.

    Used by ad-hoc test scripts; FastAPI dependencies decode tokens directly
    in :mod:`app.dependencies`.
    """
    return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])


# ── Internal helpers ─────────────────────────────────────────────────────────


async def _get_or_create_user(
    mobile: str, db: AsyncSession
) -> tuple[User, Patient | None]:
    """Look up the User by mobile, creating one (with a Patient row) if missing.

    The Patient row gets a placeholder name ``"Patient {last 4 of mobile}"``
    and a default AI health score of 75. Real names come in from the
    profile-edit screen later.

    Returns:
        ``(user, patient)`` — ``patient`` may be ``None`` for staff accounts
        that share this code path in the future.
    """
    user = (
        await db.execute(select(User).where(User.mobile == mobile))
    ).scalar_one_or_none()

    if user is None:
        assert_mobile_not_protected(mobile)
        user = User(mobile=mobile, role=UserRole.patient, is_active=True)
        db.add(user)
        await db.flush()  # populate user.id without committing yet

        patient = Patient(
            user_id=user.id,
            full_name=f"Patient {mobile[-4:]}",
            ai_health_score=75,
            ai_score_delta=0,
        )
        db.add(patient)
        await db.flush()
        log.info("user_created", role="patient")
    else:
        # Same defensive ordering as the OTP-verify / refresh paths — a
        # caregiver may own multiple Patient rows (self + dependents), so
        # ``scalar_one_or_none`` would crash. Pick the oldest, which is
        # always the self-Patient.
        patient = (
            await db.execute(
                select(Patient)
                .where(Patient.user_id == user.id)
                .order_by(Patient.created_at.asc())
                .limit(1)
            )
        ).scalars().first()

    return user, patient


def _create_access_token(
    user: User,
    patient: Patient | None,
    doctor_id: UUID | None = None,
) -> str:
    """Build a short-lived (default 24 h) access token.

    Payload claims:
        ``sub``        — User UUID.
        ``role``       — ``UserRole`` value as string.
        ``patient_id`` — Patient UUID or ``None`` (set for role=patient only).
        ``doctor_id``  — Doctor UUID or ``None`` (set for role=doctor only).
        ``iat`` / ``exp`` — epoch seconds.
    """
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role.value,
        "patient_id": str(patient.id) if patient else None,
        "doctor_id": str(doctor_id) if doctor_id else None,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def _create_refresh_token(user: User) -> str:
    """Build a long-lived (default 30 d) refresh token.

    Payload includes ``"type": "refresh"`` so any future code that wants to
    distinguish access from refresh tokens at decode time can do so without
    inspecting the storage layer.
    """
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


# ── Two-step patient login (password + OTP) ─────────────────────────────────


async def verify_password_and_dispatch_otp(
    mobile: str,
    password: str,
    redis_client: object,
    db: AsyncSession,
) -> dict:
    """Step 1 of the patient login flow.

    Validates the mobile + password against the ``users`` table. On success,
    dispatches a fresh OTP to the same mobile so the client can complete
    step 2 via ``verify_otp``.

    Why a single combined call?
        Front-end UX: one click on "Continue" advances the user from the
        password screen to the OTP screen — the server fires the OTP so the
        client doesn't need a second round-trip.

    Args:
        mobile: 10-digit Indian mobile (already stripped of country code).
        password: Plaintext password submitted by the client.
        redis_client: Redis-compatible async client for OTP storage.
        db: Active SQLAlchemy session.

    Returns:
        ``{"message": ..., "expires_in": 300}`` — same shape as :func:`send_otp`.

    Raises:
        ValueError: Mobile not found, account inactive, password mismatch.
            The router translates this into HTTP 401. We deliberately use a
            single generic message so attackers cannot enumerate registered
            mobiles by probing error text.
    """
    user = (
        await db.execute(select(User).where(User.mobile == mobile))
    ).scalar_one_or_none()

    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise ValueError("Invalid mobile or password")

    # Password is good — fire the OTP. We do NOT mint a JWT here; the access
    # token is only issued after the OTP step succeeds.
    return await send_otp(mobile, redis_client)


async def staff_login(
    username: str,
    password: str,
    redis_client: object,
    db: AsyncSession,
) -> dict:
    """Verify staff credentials and mint an access + refresh JWT pair.

    Staff (doctors, admin, pharmacist, nurse) sign in with an email-style
    username (e.g. ``ramesh.kumar@regencyhealth.co.in``) and password — no
    OTP step. The email column is unique and indexed (migration 0004).

    For doctors the resulting JWT carries a ``doctor_id`` claim looked up
    from the linked :class:`Doctor` row, so the doctor portal can resolve
    "my queue", "my prescriptions", etc. without a follow-up DB hit.

    Args:
        username: Email-style staff username.
        password: Plaintext password from the login form.
        redis_client: Redis client used for the refresh-token allow-list.
        db: Active SQLAlchemy session.

    Returns:
        ``{access_token, refresh_token, role, display_name, username,
        doctor_id}``. ``doctor_id`` is ``None`` for non-doctor staff.

    Raises:
        ValueError: Unknown email, inactive user, or password mismatch.
            A single generic message is used so attackers cannot probe
            which emails are registered.
    """
    from app.models.doctor import Doctor  # local — avoid auth_service ↔ doctor import cycle

    email = username.strip().lower()
    user = (
        await db.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()

    if (
        user is None
        or not user.is_active
        or user.role == UserRole.patient
        or not verify_password(password, user.password_hash)
    ):
        raise ValueError("Invalid username or password")

    # Resolve doctor_id + display name for doctors. All other staff fall back
    # to a humanised role label ("hr_manager" → "Hr Manager") so seeded,
    # name-less accounts read cleanly in the staff UI.
    doctor_id: UUID | None = None
    display_name = user.role.value.replace("_", " ").title()
    if user.role == UserRole.doctor:
        doctor = (
            await db.execute(select(Doctor).where(Doctor.user_id == user.id))
        ).scalar_one_or_none()
        if doctor is None:
            raise ValueError("Doctor profile missing for this account")
        doctor_id = doctor.id
        display_name = doctor.full_name

    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()

    access_token = _create_access_token(user, patient=None, doctor_id=doctor_id)
    refresh_token = _create_refresh_token(user)
    await redis_client.setex(  # type: ignore[attr-defined]
        f"refresh:{refresh_token}",
        settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        str(user.id),
    )

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "role": user.role.value,
        "display_name": display_name,
        "username": email,
        "doctor_id": str(doctor_id) if doctor_id else None,
    }


async def change_password(
    user_id: UUID,
    old_password: str,
    new_password: str,
    db: AsyncSession,
) -> None:
    """Rotate the patient's own password.

    Requires the **current** password as proof that the JWT-bearer also
    knows the credential — defends against a stolen access token silently
    changing the lock. Hashes the new password with bcrypt and persists
    it. The patient stays signed in; existing refresh tokens are NOT
    invalidated (a follow-up "log out other sessions" flow can add that).

    Raises:
        ValueError: User not found, account inactive, or old password
            mismatch. Router translates to HTTP 401.
    """
    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        raise ValueError("Account not found")
    if not verify_password(old_password, user.password_hash):
        raise ValueError("Current password is incorrect")

    user.password_hash = hash_password(new_password)
    await db.commit()
    log.info("password_changed", user_id=str(user.id))


# ── Forgot / reset password (self-service, unauthenticated) ────────────────


async def request_password_reset(
    mobile: str, redis_client: object, db: AsyncSession
) -> dict:
    """Send a password-reset OTP to ``mobile``, if an account exists.

    Deliberately returns the **same** message/timing whether or not the
    mobile is registered — the router must never let this endpoint be used
    to enumerate accounts (same rationale as ``verify_password_and_dispatch_otp``).

    Args:
        mobile: 10-digit Indian mobile (already normalized by the schema).
        redis_client: Redis-compatible async client.
        db: Active SQLAlchemy session (read-only here).

    Returns:
        ``{"message": ..., "expires_in": 300}`` regardless of outcome.
    """
    user = (
        await db.execute(select(User).where(User.mobile == mobile))
    ).scalar_one_or_none()

    if user is not None and user.is_active:
        otp = _make_otp()
        await redis_client.setex(f"pwreset_otp:{mobile}", 300, otp)  # type: ignore[attr-defined]
        # Dev-only — replace with SMS provider integration in production.
        print(
            f"\n{'=' * 50}\n[PASSWORD RESET OTP] Mobile: {mobile}  |  Code: {otp}  |  Expires: 5 min\n{'=' * 50}\n",
            flush=True,
        )
        log.info("password_reset_otp_sent", mobile=mobile[-4:].rjust(len(mobile), "*"))

    return {"message": "If this mobile is registered, an OTP has been sent.", "expires_in": 300}


async def verify_password_reset_otp(mobile: str, otp: str, redis_client: object) -> str:
    """Consume the reset OTP and mint a single-use reset token.

    Raises:
        ValueError: OTP missing/wrong/expired. Router maps this to HTTP 401.

    Returns:
        A random URL-safe reset token, valid for 10 minutes, that
        :func:`reset_password` will exchange for an actual password change.
    """
    stored: str | None = await redis_client.get(f"pwreset_otp:{mobile}")  # type: ignore[attr-defined]
    if not otp or stored is None or stored != otp:
        raise ValueError("Invalid or expired OTP")
    await redis_client.delete(f"pwreset_otp:{mobile}")  # type: ignore[attr-defined]

    reset_token = secrets.token_urlsafe(32)
    await redis_client.setex(f"pwreset_token:{reset_token}", 600, mobile)  # type: ignore[attr-defined]
    return reset_token


async def reset_password(
    reset_token: str, new_password: str, redis_client: object, db: AsyncSession
) -> None:
    """Exchange a reset token (from :func:`verify_password_reset_otp`) for a new password.

    The token is single-use — deleted immediately after lookup, whether or
    not the subsequent account lookup succeeds, so a stolen token can't be
    replayed.

    Raises:
        ValueError: Token unknown/expired, or the account no longer exists.
            Router maps this to HTTP 401.
    """
    mobile: str | None = await redis_client.get(f"pwreset_token:{reset_token}")  # type: ignore[attr-defined]
    if not mobile:
        raise ValueError("Invalid or expired reset token")
    await redis_client.delete(f"pwreset_token:{reset_token}")  # type: ignore[attr-defined]

    user = (
        await db.execute(select(User).where(User.mobile == mobile))
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        raise ValueError("Account not found")

    user.password_hash = hash_password(new_password)
    await db.commit()
    log.info("password_reset_completed", user_id=str(user.id))


async def register_patient(
    payload: Any,  # PatientRegisterRequest — typed via schema, kept generic to avoid circular import
    db: AsyncSession,
) -> User:
    """Create a brand-new User (role=patient) + Patient row in one transaction.

    The mobile must be unique. Password is bcrypt-hashed before insert.
    All optional clinical fields are pre-populated on the Patient row so the
    dashboard renders the user's name, blood group, conditions, and
    allergies immediately after first login.

    Args:
        payload: Validated ``PatientRegisterRequest``.
        db: Active SQLAlchemy session (caller does NOT commit; we do).

    Returns:
        The freshly inserted :class:`User` row (with ``patient`` populated
        via the same transaction).

    Raises:
        ValueError: Mobile already registered.
    """
    # DPDP §6 — consent must be free, specific, informed, unambiguous.
    # We hard-stop registration if data-processing consent isn't granted
    # so we never persist personal data we have no lawful basis to hold.
    if not payload.consent_data_processing:
        raise ValueError(
            "Data processing consent is required to create an account."
        )

    existing = (
        await db.execute(select(User).where(User.mobile == payload.mobile))
    ).scalar_one_or_none()
    if existing is not None:
        raise ValueError("An account with this mobile number already exists")

    assert_mobile_not_protected(payload.mobile)

    user = User(
        mobile=payload.mobile,
        role=UserRole.patient,
        is_active=True,
        password_hash=hash_password(payload.password),
        email=str(payload.email) if payload.email else None,
    )
    db.add(user)
    await db.flush()  # need user.id for the Patient FK

    # Normalize gender — accept any casing, fall back to None.
    gender_val: Optional[Gender] = None
    if payload.gender:
        try:
            gender_val = Gender(payload.gender.lower())
        except ValueError:
            gender_val = None

    # Import deferred to avoid a top-level circular if patient schema
    # later starts importing auth_service.
    from app.schemas.patient import DPDP_POLICY_VERSION

    # ``emergency_contact`` is a validated ``EmergencyContact`` model (or
    # None) — dump it to a plain, JSON-safe dict before handing it to the
    # ``Patient.emergency_contact`` JSON column (a raw ``date`` inside the
    # dict isn't JSON-serializable).
    emergency_contact_data = (
        payload.emergency_contact.model_dump(mode="json")
        if payload.emergency_contact is not None
        else None
    )

    now = datetime.now(timezone.utc)
    patient = Patient(
        user_id=user.id,
        full_name=payload.full_name.strip(),
        date_of_birth=payload.date_of_birth,
        gender=gender_val,
        blood_group=payload.blood_group,
        conditions=payload.conditions or [],
        allergies=payload.allergies or [],
        emergency_contact=emergency_contact_data,
        # Sensible starting score so the dashboard's risk widget has something
        # to render before the AI summary task ever runs.
        ai_health_score=75,
        ai_score_delta=0,
        # ── Address (all optional at schema layer) ─────────────────────
        address_line1=payload.address_line1,
        address_line2=payload.address_line2,
        landmark=payload.landmark,
        city=payload.city,
        district=payload.district,
        state=payload.state,
        country=payload.country or "India",
        pincode=payload.pincode,
        # ── DPDP consents — timestamps captured for audit trail ────────
        consent_data_processing=True,           # already validated above
        consent_data_processing_at=now,
        consent_marketing=bool(payload.consent_marketing),
        consent_marketing_at=now if payload.consent_marketing else None,
        consent_abdm_sharing=bool(payload.consent_abdm_sharing),
        consent_abdm_sharing_at=now if payload.consent_abdm_sharing else None,
        consent_policy_version=DPDP_POLICY_VERSION,
    )
    db.add(patient)
    await db.flush()
    await db.commit()
    log.info(
        "patient_registered",
        mobile=payload.mobile[-4:].rjust(len(payload.mobile), "*"),
        consent_marketing=patient.consent_marketing,
        consent_abdm=patient.consent_abdm_sharing,
    )
    return user
