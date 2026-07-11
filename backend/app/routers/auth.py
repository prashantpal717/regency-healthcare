"""Authentication routes for the patient-facing two-step flow + registration.

Endpoints
---------
``POST /api/auth/patient/register``  Self-service patient sign-up (mobile,
                                     password, full clinical profile).
``POST /api/auth/patient/login``     Step 1: verify mobile + password and
                                     dispatch an OTP. No JWT issued yet.
``POST /api/auth/otp/send``          Resend an OTP (e.g. on the OTP screen).
``POST /api/auth/otp/verify``        Step 2: exchange OTP for access +
                                     refresh tokens.
``POST /api/auth/forgot-password/request``  Send a reset OTP (if the mobile
                                     is registered).
``POST /api/auth/forgot-password/verify``   Exchange the OTP for a
                                     single-use reset token.
``POST /api/auth/forgot-password/reset``    Exchange the reset token for a
                                     new password.
``POST /api/auth/refresh``           Mint a new access token from a refresh
                                     token.
``POST /api/auth/logout``            Revoke a refresh token.

Notes
-----
- This router is **patient-only**. Staff (admin / doctor / pharmacist / nurse)
  authenticate via the demo handler in ``mocks/handlers/doctor.ts`` for the
  MVP — wire a real password / SSO endpoint in production.
- The two-step flow is mandatory for fresh logins. The OTP-only "magic link"
  path was removed when self-service registration shipped — without it we
  couldn't tell a brand-new mobile from a typo.
- All token logic lives in :mod:`app.services.auth_service`. The router is
  intentionally thin: schema-validate the request, call the service, map
  ``ValueError`` → 401.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.redis_client import get_redis
from app.dependencies import CurrentUser, get_current_user
from app.schemas.auth import (
    ChangePasswordRequest,
    ChangePasswordResponse,
    ForgotPasswordRequest,
    ForgotPasswordRequestResponse,
    ForgotPasswordVerifyRequest,
    ForgotPasswordVerifyResponse,
    LogoutRequest,
    OTPSendRequest,
    OTPSendResponse,
    OTPVerifyRequest,
    PatientLoginRequest,
    PatientLoginResponse,
    PatientRegisterRequest,
    RefreshRequest,
    ResetPasswordRequest,
    ResetPasswordResponse,
    StaffLoginRequest,
    StaffLoginResponse,
    TokenResponse,
)
from app.services import auth_service
from app.utils.rate_limit import rate_limit

router = APIRouter(prefix="/api/auth", tags=["auth"])


# ── Patient self-registration ───────────────────────────────────────────────


@router.post(
    "/patient/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_patient(
    body: PatientRegisterRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
    _rl: None = Depends(
        rate_limit("register", settings.RATE_LIMIT_REGISTER_MAX, settings.RATE_LIMIT_REGISTER_WINDOW_S)
    ),
) -> TokenResponse:
    """Create a brand-new patient account with full clinical profile.

    On success we immediately mint access + refresh tokens so the user lands
    in the portal without a second login round-trip. The OTP step is skipped
    for the first session — they've just demonstrated mobile ownership by
    typing it, and the password is being stored fresh — but every subsequent
    login still requires password + OTP.
    """
    try:
        user = await auth_service.register_patient(body, db)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    # Re-fetch with the Patient row attached so we can stamp the JWT correctly.
    from sqlalchemy import select  # local import keeps router import-graph thin
    from app.models.patient import Patient

    patient = (
        await db.execute(select(Patient).where(Patient.user_id == user.id))
    ).scalar_one_or_none()

    access_token = auth_service._create_access_token(user, patient)
    refresh_token = auth_service._create_refresh_token(user)
    await redis.setex(
        f"refresh:{refresh_token}",
        auth_service.settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        str(user.id),
    )

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        patient_id=patient.id if patient else None,
        role=user.role.value,
    )


# ── Two-step login ──────────────────────────────────────────────────────────


@router.post("/patient/login", response_model=PatientLoginResponse)
async def patient_login(
    body: PatientLoginRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
    _rl: None = Depends(
        rate_limit("login", settings.RATE_LIMIT_LOGIN_MAX, settings.RATE_LIMIT_LOGIN_WINDOW_S)
    ),
) -> PatientLoginResponse:
    """Step 1: verify mobile + password and dispatch an OTP.

    Returns ``next_step="otp"`` to tell the client to advance to the OTP
    screen. The actual JWT is only issued by ``/otp/verify`` (step 2).

    Raises:
        HTTPException 401: Mobile not found, account inactive, or password
            mismatch. A single generic message keeps attackers from probing
            which mobiles are registered.
    """
    try:
        result = await auth_service.verify_password_and_dispatch_otp(
            body.mobile, body.password, redis, db
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return PatientLoginResponse(
        next_step="otp",
        message=result["message"],
        expires_in=result["expires_in"],
    )


# ── Staff login (single-step, no OTP) ───────────────────────────────────────


@router.post("/staff/login", response_model=StaffLoginResponse)
async def staff_login(
    body: StaffLoginRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> StaffLoginResponse:
    """Doctor / admin / pharmacist / nurse sign-in.

    Looks the staff user up by ``users.email`` (case-insensitive) and
    verifies the bcrypt password. The JWT carries ``doctor_id`` for
    doctors so the doctor portal can resolve "my queue" without a DB lookup.

    Raises:
        HTTPException 401: Unknown email, account inactive, or wrong
            password. A single generic message keeps the surface flat for
            account enumeration probes.
    """
    try:
        result = await auth_service.staff_login(body.username, body.password, redis, db)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return StaffLoginResponse(**result)


# ── OTP ─────────────────────────────────────────────────────────────────────


@router.post("/otp/send", response_model=OTPSendResponse)
async def send_otp(
    body: OTPSendRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
    _rl: None = Depends(
        rate_limit("otp_send", settings.RATE_LIMIT_OTP_MAX, settings.RATE_LIMIT_OTP_WINDOW_S)
    ),
) -> OTPSendResponse:
    """Resend an OTP (useful when the patient ran out of time on the OTP screen).

    Does NOT require password verification — the OTP itself is the proof of
    mobile ownership. In dev the OTP is always ``1234`` and is printed to
    the backend console.
    """
    result = await auth_service.send_otp(body.mobile, redis)
    return OTPSendResponse(**result)


@router.post("/otp/verify", response_model=TokenResponse)
async def verify_otp(
    body: OTPVerifyRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
    _rl: None = Depends(
        rate_limit("otp_verify", settings.RATE_LIMIT_OTP_MAX, settings.RATE_LIMIT_OTP_WINDOW_S)
    ),
) -> TokenResponse:
    """Step 2: verify the OTP and issue access + refresh JWTs.

    The user must already exist (created either via ``/patient/register`` or
    seed data). Auto-creation was removed when self-service registration
    shipped — typos would otherwise silently create orphan accounts.

    Side effects:
        - Stamps ``users.last_login_at``.
        - Stores the refresh token in Redis keyed by token value with a
          ``REFRESH_TOKEN_EXPIRE_DAYS`` TTL.

    Raises:
        HTTPException 401: OTP wrong/expired, or mobile has no account yet.
    """
    try:
        return await auth_service.verify_otp(body.mobile, body.otp, redis, db)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


# ── Forgot / reset password ─────────────────────────────────────────────────


@router.post("/forgot-password/request", response_model=ForgotPasswordRequestResponse)
async def forgot_password_request(
    body: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
    _rl: None = Depends(
        rate_limit(
            "forgot_password_request",
            settings.RATE_LIMIT_PW_RESET_MAX,
            settings.RATE_LIMIT_PW_RESET_WINDOW_S,
        )
    ),
) -> ForgotPasswordRequestResponse:
    """Step 1: send an OTP to reset the password for ``mobile``, if registered.

    Always returns the same message regardless of whether the account
    exists — see ``auth_service.request_password_reset`` for the
    enumeration-safety rationale.
    """
    result = await auth_service.request_password_reset(body.mobile, redis, db)
    return ForgotPasswordRequestResponse(**result)


@router.post("/forgot-password/verify", response_model=ForgotPasswordVerifyResponse)
async def forgot_password_verify(
    body: ForgotPasswordVerifyRequest,
    redis=Depends(get_redis),
    _rl: None = Depends(
        rate_limit("forgot_password_verify", settings.RATE_LIMIT_OTP_MAX, settings.RATE_LIMIT_OTP_WINDOW_S)
    ),
) -> ForgotPasswordVerifyResponse:
    """Step 2: verify the OTP and exchange it for a single-use reset token.

    The token (not a JWT) is what step 3 needs — verifying OTP ownership
    must never itself grant a session.

    Raises:
        HTTPException 401: OTP wrong/expired.
    """
    try:
        reset_token = await auth_service.verify_password_reset_otp(body.mobile, body.otp, redis)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return ForgotPasswordVerifyResponse(reset_token=reset_token)


@router.post("/forgot-password/reset", response_model=ResetPasswordResponse)
async def forgot_password_reset(
    body: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> ResetPasswordResponse:
    """Step 3: exchange the reset token from step 2 for a new password.

    Raises:
        HTTPException 401: Token unknown/expired, or the account is gone.
    """
    try:
        await auth_service.reset_password(body.reset_token, body.new_password, redis, db)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return ResetPasswordResponse()


# ── Session lifecycle ───────────────────────────────────────────────────────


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


@router.post("/patient/change-password", response_model=ChangePasswordResponse)
async def change_password(
    body: ChangePasswordRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChangePasswordResponse:
    """Patient rotates their own password.

    Requires the access token (proves session) AND the current password
    (proves the human, not just the device). New password is bcrypt-hashed
    server-side.
    """
    try:
        await auth_service.change_password(user.user_id, body.old_password, body.new_password, db)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return ChangePasswordResponse()


@router.post("/staff/change-password", response_model=ChangePasswordResponse)
async def staff_change_password(
    body: ChangePasswordRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChangePasswordResponse:
    """Staff member (admin / doctor / pharmacist / nurse / senior_pharmacist /
    inventory_manager) rotates their own password from the in-portal
    profile page.

    Same service call as the patient flow — ``auth_service.change_password``
    is role-agnostic; it verifies the old password, bcrypt-hashes the new
    one, and persists. The split route exists so staff calls show up in
    audit + logs under a distinct path.
    """
    try:
        await auth_service.change_password(
            user.user_id, body.old_password, body.new_password, db
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return ChangePasswordResponse()


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: LogoutRequest, redis=Depends(get_redis)) -> None:
    """Revoke a refresh token by removing it and adding it to the blacklist.

    The blacklist entry expires when the token would have anyway, so memory
    use is bounded.
    """
    await auth_service.logout(body.refresh_token, redis)
