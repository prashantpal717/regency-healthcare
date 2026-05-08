from __future__ import annotations

import random
import string
from datetime import datetime, timedelta, timezone
from uuid import UUID

import structlog
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.schemas.auth import TokenResponse

log = structlog.get_logger()


def _make_otp() -> str:
    if settings.is_development:
        return "1234"
    return "".join(random.choices(string.digits, k=4))


async def send_otp(mobile: str, redis_client: object) -> dict:
    otp = _make_otp()
    await redis_client.setex(f"otp:{mobile}", 300, otp)  # type: ignore[attr-defined]
    # Dev OTP always printed to console — no SMS gateway
    print(f"\n{'='*50}\n[OTP] Mobile: {mobile}  |  Code: {otp}  |  Expires: 5 min\n{'='*50}\n", flush=True)
    log.info("otp_sent", mobile=mobile[-4:].rjust(len(mobile), "*"))
    return {"message": "OTP sent", "expires_in": 300}


async def verify_otp(
    mobile: str, otp: str, redis_client: object, db: AsyncSession
) -> TokenResponse:
    stored: str | None = await redis_client.get(f"otp:{mobile}")  # type: ignore[attr-defined]
    if stored != otp:
        raise ValueError("Invalid or expired OTP")
    await redis_client.delete(f"otp:{mobile}")  # type: ignore[attr-defined]

    user, patient = await _get_or_create_user(mobile, db)
    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()

    access_token = _create_access_token(user, patient)
    refresh_token = _create_refresh_token(user)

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
    await redis_client.delete(f"refresh:{refresh_token}")  # type: ignore[attr-defined]
    ttl = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400
    await redis_client.setex(f"blacklist:{refresh_token}", ttl, "1")  # type: ignore[attr-defined]


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])


async def _get_or_create_user(
    mobile: str, db: AsyncSession
) -> tuple[User, Patient | None]:
    user = (
        await db.execute(select(User).where(User.mobile == mobile))
    ).scalar_one_or_none()

    if user is None:
        user = User(mobile=mobile, role=UserRole.patient, is_active=True)
        db.add(user)
        await db.flush()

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
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
