"""FastAPI dependency-injection helpers for authentication and authorisation.

Every protected endpoint depends on one of:
    - :func:`get_current_user`    — any authenticated user
    - :func:`get_current_patient` — must be a patient with a linked profile
    - :func:`get_current_doctor`  — must hold the ``doctor`` role
    - :func:`get_current_admin`   — must hold ``admin`` or ``doctor``

Auth model
----------
Tokens are HS256-signed JWTs issued by :mod:`app.routers.auth`. The payload
shape is::

    {
        "sub":        "<user uuid>",
        "role":       "patient" | "doctor" | "admin" | "pharmacist",
        "patient_id": "<patient uuid>"   # only for role == "patient"
    }

Headers must include ``Authorization: Bearer <jwt>``. A missing or invalid
token always produces ``401`` with the standard ``WWW-Authenticate``
challenge so well-behaved clients can re-auth automatically.

Why a CurrentUser DTO instead of the ORM model?
    Decoding a JWT is cheap; loading the user row is not. Routes rarely
    need the full row — they need the id + role + patient_id. Keep the
    common case fast and let the few routes that need richer data load it
    explicitly via :data:`AsyncSession`.
"""

from __future__ import annotations

from uuid import UUID

import structlog
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import AsyncSession, get_db  # noqa: F401 — re-exported for routers

log = structlog.get_logger()

# ``auto_error=False`` lets us raise our own 401 with a custom detail string
# instead of FastAPI's default "Not authenticated".
_bearer = HTTPBearer(auto_error=False)


class CurrentUser:
    """Lightweight bearer-token DTO injected into protected routes.

    Args:
        user_id:    Authenticated user's UUID (``sub`` claim).
        role:       Application role (``patient`` / ``doctor`` / ``admin`` /
                    ``pharmacist`` / ``nurse``).
        patient_id: Linked patient profile UUID, populated only for
                    ``role == "patient"``.
        doctor_id:  Linked doctor profile UUID, populated only for
                    ``role == "doctor"``. Mirrors ``patient_id`` so the
                    doctor portal can resolve "my queue", "my prescriptions",
                    etc. without a follow-up DB lookup.

    Notes:
        Intentionally not a Pydantic model — this is internal plumbing, not
        a request/response schema, and keeping it as a plain class avoids
        per-request validation overhead.
    """

    def __init__(
        self,
        user_id: UUID,
        role: str,
        patient_id: UUID | None = None,
        doctor_id: UUID | None = None,
    ) -> None:
        self.user_id = user_id
        self.role = role
        self.patient_id = patient_id
        self.doctor_id = doctor_id


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> CurrentUser:
    """Decode and validate the bearer token, returning a :class:`CurrentUser`.

    Raises:
        HTTPException 401: Missing token, malformed claims, expired signature,
            or signature mismatch. Always sent with ``WWW-Authenticate:
            Bearer`` so clients prompt for re-auth.
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except JWTError as exc:
        # Don't leak the underlying parser error to the client; structured
        # logging captures it for debugging.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    sub = payload.get("sub")
    role = payload.get("role")
    if not sub or not role:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token")

    patient_id_raw = payload.get("patient_id")
    patient_id = UUID(patient_id_raw) if patient_id_raw else None
    doctor_id_raw = payload.get("doctor_id")
    doctor_id = UUID(doctor_id_raw) if doctor_id_raw else None

    return CurrentUser(
        user_id=UUID(sub),
        role=role,
        patient_id=patient_id,
        doctor_id=doctor_id,
    )


async def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> CurrentUser | None:
    """Return the authenticated user when a valid token is present, else ``None``.

    Mirrors :func:`get_current_user` but never raises 401 — used by routes
    that work for both signed-in staff (so audit logs carry a user_id) and
    anonymous demo callers. The pharmacy MVP queue + dispense endpoints
    follow this pattern to match the existing admin-portal convention of
    deferring RBAC enforcement to the frontend ``<AdminGuard>``.
    """
    if not credentials:
        return None
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except JWTError:
        return None
    sub = payload.get("sub")
    role = payload.get("role")
    if not sub or not role:
        return None
    patient_id_raw = payload.get("patient_id")
    doctor_id_raw = payload.get("doctor_id")
    try:
        return CurrentUser(
            user_id=UUID(sub),
            role=role,
            patient_id=UUID(patient_id_raw) if patient_id_raw else None,
            doctor_id=UUID(doctor_id_raw) if doctor_id_raw else None,
        )
    except Exception:
        return None


async def get_current_patient(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Ensure the caller is a patient with a linked profile.

    Raises:
        HTTPException 403: Caller is not a patient or has no ``patient_id``
            in the token (a pre-onboarding edge case).
    """
    if user.role != "patient":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Patients only")
    if not user.patient_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No patient profile")
    return user


async def get_active_patient_id(
    request: Request,
    user: CurrentUser = Depends(get_current_patient),
) -> UUID:
    """Resolve which patient_id the caller is acting AS for this request.

    Behaviour:
      * ``X-Acting-For: <patient_uuid>`` header present → validate the
        caller has an ACTIVE caregiver relationship with that patient,
        return the dependent's UUID. 403 on missing / revoked / wrong
        owner.
      * Header absent → return the caller's own ``user.patient_id``.

    This lets every existing ``/patients/me/*`` endpoint stay unchanged
    in its URL while transparently routing to dependent data when a
    caregiver has switched context in the frontend — no parallel
    "for-dependent" endpoint family needed.
    """
    # Local imports to avoid a circular at module import time
    # (caregiver_service ↔ dependencies otherwise loop).
    from app.database import get_db
    from app.services.caregiver_service import _load_active_relationship_by_patient

    acting_for = request.headers.get("x-acting-for") or request.headers.get("X-Acting-For")
    if not acting_for:
        assert user.patient_id is not None
        return user.patient_id

    try:
        target = UUID(acting_for.strip())
    except (ValueError, AttributeError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Malformed X-Acting-For header")

    # No-op header pointing at the caller's own profile → fall through.
    if user.patient_id and target == user.patient_id:
        return user.patient_id

    # Validate the caregiver relationship. Re-uses the same helper the
    # caregiver router uses, so the permission semantics stay identical.
    db_gen = get_db()
    db_session: AsyncSession = await db_gen.__anext__()
    try:
        try:
            await _load_active_relationship_by_patient(user.user_id, target, db_session)
        except PermissionError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    finally:
        await db_gen.aclose()

    return target


async def get_current_doctor(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Ensure the caller holds the ``doctor`` role and has a linked profile.

    Raises:
        HTTPException 403: Caller is not a doctor or has no ``doctor_id``
            in the token (a pre-onboarding edge case).
    """
    if user.role != "doctor":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Doctors only")
    if not user.doctor_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No doctor profile")
    return user


async def get_current_front_desk(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Ensure the caller is a front-desk receptionist or admin.

    Reception (`front_desk`) and `admin` both have access — admins can
    cover the desk if needed. Clinical roles (doctor / nurse / pharmacist)
    are intentionally excluded; they use their own role-gated routes.

    Raises:
        HTTPException 403: Caller's role is not ``front_desk`` or ``admin``.
    """
    if user.role not in ("front_desk", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Front-desk staff only",
        )
    return user


async def get_current_billing_staff(
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    """Ensure the caller may operate the billing desk.

    Collections, account management, discounts, and day-close are performed
    by ``cashier`` / ``billing_exec`` / ``finance`` and ``admin``. Clinical
    roles are excluded — they use their own surfaces. (Catalogue *config* is
    further restricted to admin/finance via :func:`get_current_billing_admin`.)
    """
    if user.role not in ("cashier", "billing_exec", "finance", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Billing staff only",
        )
    return user


async def get_current_billing_admin(
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    """Ensure the caller may configure the billing catalogue.

    Tariff / rate-plan / payer setup is owned by hospital ``admin`` and the
    ``finance`` team (role matrix in ``docs/billing-payments-portal-design.md``
    §7). Collection-only roles (cashier / billing_exec) and clinical roles
    are intentionally excluded from catalogue configuration.

    Raises:
        HTTPException 403: Caller's role is not ``admin`` or ``finance``.
    """
    if user.role not in ("admin", "finance"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Billing administrators only",
        )
    return user


async def get_current_employee(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Ensure the caller may reach the Employee Self-Service (ESS) surface.

    ESS is open to every internal staff identity: the employee themselves,
    their HR managers, payroll admins, and hospital ``admin`` (who can
    oversee). Patients and unrelated roles are excluded. HR programme S0;
    see ``docs/employee-hr-erp-portal-design.md``.

    Raises:
        HTTPException 403: Caller's role is outside the ESS allow-list.
    """
    if user.role not in ("employee", "hr_manager", "payroll_admin", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employees only")
    return user


async def get_current_hr(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Ensure the caller may operate the HR admin surface.

    Employee lifecycle (onboard→exit), leave/attendance policy, directory and
    credentialing review are owned by ``hr_manager`` and hospital ``admin``.

    Raises:
        HTTPException 403: Caller's role is not ``hr_manager`` or ``admin``.
    """
    if user.role not in ("hr_manager", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="HR staff only")
    return user


async def get_current_payroll(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Ensure the caller may operate payroll.

    Salary structures, payroll runs and statutory outputs are owned by
    ``payroll_admin``, ``finance`` (shared with the billing programme) and
    hospital ``admin``.

    Raises:
        HTTPException 403: Caller's role is not ``payroll_admin``, ``finance``
            or ``admin``.
    """
    if user.role not in ("payroll_admin", "finance", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Payroll staff only")
    return user


async def get_current_inventory_staff(
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    """Ensure the caller may operate the Inventory portal.

    The general (non-drug) supply chain is run by ``inventory_manager``,
    ``store_keeper`` and ``procurement_officer``, with hospital ``admin``
    able to oversee. Separation of duties between these roles (receive ≠
    approve PO ≠ pay) is enforced per-action in later phases; this gate is
    the portal-entry allow-list. Clinical/billing roles are excluded.

    Raises:
        HTTPException 403: Caller's role is outside the inventory allow-list.
    """
    if user.role not in (
        "inventory_manager",
        "store_keeper",
        "procurement_officer",
        "admin",
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inventory staff only",
        )
    return user


async def get_current_analytics_user(
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    """Ensure the caller may use the AI Analytics (leadership chat) surface.

    Allowed roles: ``leadership_analytics`` (the dedicated, narrow identity the
    analytics platform is designed around) and ``admin`` (oversight). This gate
    only controls who can *reach* the chat — it is NOT the data boundary. What
    data each request can touch is enforced independently by the per-domain
    credential/allow-list + query validator (build plan §3), so even an admin
    cannot pull a domain the analytics layer hasn't granted.

    Raises:
        HTTPException 403: Caller's role is not ``leadership_analytics`` or
            ``admin``.
    """
    if user.role not in ("leadership_analytics", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Leadership analytics access only",
        )
    return user


async def get_current_command_centre(
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    """Ensure the caller may reach the Aria-Voice Command Centre.

    Allowed roles: ``command_centre`` (the dedicated, narrow ops identity the
    voice dashboard is designed around) and ``admin`` (oversight). This gate
    only controls who can *read* the dashboard surfaces; the internal ingest
    endpoints the voicebot sidecar posts to are protected separately by a
    shared secret (:func:`require_voice_ingest_secret`), not a user JWT.

    Raises:
        HTTPException 403: Caller's role is not ``command_centre`` or ``admin``.
    """
    if user.role not in ("command_centre", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Command Centre access only",
        )
    return user


def require_voice_ingest_secret(request: Request) -> None:
    """Authenticate the Aria-Voice sidecar on internal call-ingest endpoints.

    The voicebot runs as a separate local process (no user session), so its
    ``/api/voice/calls/*`` and ``/api/voice/health/*`` writes are authenticated
    with a shared secret in the ``X-Voice-Ingest-Secret`` header rather than a
    JWT. The secret lives in ``settings.VOICE_INGEST_SECRET`` (both processes
    read it from the same ``.env``).

    Security:
        Fails closed. If the server has no secret configured the endpoint is
        unusable (503) rather than open — an unset secret must never mean
        "allow anyone to write call records". The header is compared with
        :func:`hmac.compare_digest` to avoid timing-based secret recovery.

    Raises:
        HTTPException 503: No ``VOICE_INGEST_SECRET`` configured server-side.
        HTTPException 401: Missing or mismatched header.
    """
    import hmac

    configured = settings.VOICE_INGEST_SECRET
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Voice ingest is not configured",
        )
    presented = request.headers.get("x-voice-ingest-secret") or ""
    if not hmac.compare_digest(presented, configured):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid voice ingest credentials",
        )


async def get_current_ipd_read(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Ensure the caller may read IPD census/board/admission data.

    G13 hardening: ``/api/ipd/*`` GET routes were ``get_optional_user``
    (effectively unauthenticated) through Phase 0/1 — a pilot blocker per
    ``docs/ipd-portal-design.md`` §2.4. Read access is ``nurse``,
    ``front_desk``, ``ipd_coordinator`` and ``admin`` (doc §3.2); the
    Doctor portal's IPD tab reads ``ipd_service`` in-process, not this
    router, so ``doctor`` is intentionally not in this list.

    Raises:
        HTTPException 403: Caller's role is outside the IPD read allow-list.
    """
    if user.role not in ("nurse", "front_desk", "ipd_coordinator", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="IPD staff only")
    return user


async def get_current_ipd_write(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Ensure the caller may admit / transfer / discharge / decide requests.

    ``ipd_coordinator`` and ``front_desk`` both run the admit wizard (D5:
    "Both" — Kanpur/Lucknow have admission desks, Gorakhpur front desk
    doubles up); ``nurse`` is kept for the Phase-0 direct-admit flow's
    backward compatibility; ``admin`` can always cover.

    Raises:
        HTTPException 403: Caller's role is outside the IPD write allow-list.
    """
    if user.role not in ("ipd_coordinator", "front_desk", "nurse", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="IPD staff only")
    return user


async def get_current_housekeeping(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Ensure the caller may work the bed-turnover queue.

    ``housekeeping`` is deliberately scoped to the turnover queue only (doc
    §3.2) — it does not get general ward/bed/admission read access.
    ``ipd_coordinator``/``admin`` can oversee.

    Raises:
        HTTPException 403: Caller's role is outside the housekeeping allow-list.
    """
    if user.role not in ("housekeeping", "ipd_coordinator", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Housekeeping only")
    return user


async def get_current_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Ensure the caller is an admin or doctor (admin-shared endpoints).

    Used for routes that admins manage but doctors also need (e.g. the
    grievance queue). Bare admin-only routes should write a stricter check
    inline.

    Raises:
        HTTPException 403: Caller's role is not ``admin`` or ``doctor``.
    """
    if user.role not in ("admin", "doctor"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin/Doctor only")


async def require_whatsapp_signature(request: Request) -> None:
    """Verify a Meta WhatsApp Cloud API webhook POST via ``X-Hub-Signature-256``.

    Meta signs every webhook delivery with an HMAC-SHA256 of the *raw* request
    body, keyed by the Meta App Secret, sent as ``sha256=<hexdigest>`` in the
    ``X-Hub-Signature-256`` header. There is no per-request shared secret like
    the voicebot's ``X-Voice-Ingest-Secret`` — anyone on the internet can POST
    to this public webhook URL, so the signature is the only thing standing
    between us and a forged inbound message.

    Security:
        Fails closed, mirroring :func:`require_voice_ingest_secret`: an
        unconfigured ``WHATSAPP_APP_SECRET`` makes the endpoint unusable
        (503) rather than silently accepting unsigned payloads. The digest
        comparison uses :func:`hmac.compare_digest` (timing-safe).

    Raises:
        HTTPException 503: No ``WHATSAPP_APP_SECRET`` configured server-side.
        HTTPException 401: Missing, malformed, or mismatched signature header.
    """
    import hashlib
    import hmac

    configured = settings.WHATSAPP_APP_SECRET
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="WhatsApp webhook is not configured",
        )

    header = request.headers.get("x-hub-signature-256") or ""
    prefix = "sha256="
    if not header.startswith(prefix):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed signature",
        )

    body = await request.body()
    expected = hmac.new(configured.encode("utf-8"), body, hashlib.sha256).hexdigest()
    presented = header[len(prefix):]
    if not hmac.compare_digest(presented, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook signature",
        )
