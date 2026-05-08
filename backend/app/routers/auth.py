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
    result = await auth_service.send_otp(body.mobile, redis)
    return OTPSendResponse(**result)


@router.post("/otp/verify", response_model=TokenResponse)
async def verify_otp(
    body: OTPVerifyRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> TokenResponse:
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
    try:
        return await auth_service.refresh_access_token(body.refresh_token, redis, db)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: LogoutRequest, redis=Depends(get_redis)) -> None:
    await auth_service.logout(body.refresh_token, redis)
