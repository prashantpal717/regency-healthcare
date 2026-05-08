from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class OTPSendRequest(BaseModel):
    mobile: str = Field(..., min_length=10, max_length=15)


class OTPSendResponse(BaseModel):
    message: str
    expires_in: int


class OTPVerifyRequest(BaseModel):
    mobile: str
    otp: str = Field(..., min_length=4, max_length=6)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    patient_id: UUID | None = None
    role: str


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str


class TokenPayload(BaseModel):
    sub: str  # user_id
    role: str
    exp: int
