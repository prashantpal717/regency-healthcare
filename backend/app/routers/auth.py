"""Authentication routes for the patient-facing OTP flow.

Endpoints
---------
``POST /api/auth/otp/send``     Request an OTP for a mobile number.
``POST /api/auth/otp/verify``   Exchange OTP for access + refresh tokens.
``POST /api/auth/refresh``      Mint a new access token from a refresh token.
``POST /api/auth/logout``       Revoke a refresh token.

Notes
-----
- This router is **patient-only**. Staff (admin / doctor / pharmacist) use
  the demo username/password handler in :mod:`mocks/handlers/doctor.ts` for
  the MVP — replace with a real password / SSO endpoint in production.
- All token logic lives in :mod:`app.services.auth_service`. The router is
  intentionally thin: schema-validate the request, call the service, map
  ``ValueError`` → 401.
- OTP delivery is mocked in dev (printed to stdout). See
  :func:`app.services.auth_service.send_otp` for the rotation point.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.redis_client import get_redis
from app.schemas.auth import (
    LogoutRequest,
    OTPSendRequest,
    OTPSendResponse,
    OTPVerifyRequest,
    RefreshRequest,
    TokenResponse,
)
from app.services import auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/otp/send", response_model=OTPSendResponse)
async def send_otp(
    body: OTPSendRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> OTPSendResponse:
    """Generate a one-time password and store it in Redis with a 5-min TTL.

    In development the OTP is always ``1234`` and is printed to the backend
    console (no SMS gateway is configured). The response shape never reveals
    the OTP — only the expiry window — so the same contract works in prod.
    """
    result = await auth_service.send_otp(body.mobile, redis)
    return OTPSendResponse(**result)


@router.post("/otp/verify", response_model=TokenResponse)
async def verify_otp(
    body: OTPVerifyRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> TokenResponse:
    """Verify the OTP and issue access + refresh JWTs.

    Side effects:
        - Auto-creates a ``User`` + ``Patient`` row on first sign-in.
        - Stamps ``users.last_login_at``.
        - Stores the refresh token in Redis keyed by token value with a
          ``REFRESH_TOKEN_EXPIRE_DAYS`` TTL.

    Raises:
        HTTPException 401: OTP is wrong, expired, or already consumed.
    """
    try:
        return await auth_service.verify_otp(body.mobile, body.otp, redis, db)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    body: RefreshRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> TokenResponse:
    """Exchange a valid refresh token for a fresh access token.

    The refresh token itself is **not** rotated — clients keep it until
    logout or expiry. If you need rotation later, mint a new one here and
    blacklist the old one.

    Raises:
        HTTPException 401: Refresh token is unknown, expired, or revoked.
    """
    try:
        return await auth_service.refresh_access_token(body.refresh_token, redis, db)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: LogoutRequest, redis=Depends(get_redis)) -> None:
    """Revoke a refresh token by removing it and adding it to the blacklist.

    The blacklist entry expires when the token would have anyway, so memory
    use is bounded.
    """
    await auth_service.logout(body.refresh_token, redis)
