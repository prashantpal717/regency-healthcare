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
``refresh:{token}``               Allow-listed refresh token → user_id
``blacklist:{token}``             Revoked refresh token (TTL = remaining lifetime)
================================  ====================================
"""

from __future__ import annotations

import random
import string
from datetime import datetime, timedelta, timezone
from uuid import UUID

import structlog
from jose import JWTError, jwt  # noqa: F401  (kept for typing/import-graph stability)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.schemas.auth import TokenResponse

log = structlog.get_logger()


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

    user, patient = await _get_or_create_user(mobile, db)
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

    patient = (
        await db.execute(select(Patient).where(Patient.user_id == user.id))
    ).scalar_one_or_none()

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
        patient = (
            await db.execute(select(Patient).where(Patient.user_id == user.id))
        ).scalar_one_or_none()

    return user, patient


def _create_access_token(user: User, patient: Patient | None) -> str:
    """Build a short-lived (default 24 h) access token.

    Payload claims:
        ``sub``        — User UUID.
        ``role``       — ``UserRole`` value as string.
        ``patient_id`` — Patient UUID or ``None`` (omitted from the typed
                         dependency when null).
        ``iat`` / ``exp`` — epoch seconds.
    """
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role.value,
        "patient_id": str(patient.id) if patient else None,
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
