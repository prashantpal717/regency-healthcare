"""Consent enforcement middleware.

Before any ``/api/patients/{id}/...`` request reaches its route handler,
this middleware verifies that the patient has an active ``medical_care``
consent row in the database.  If no active consent exists, a 403 is
returned immediately.

Bypass paths
------------
Public and non-patient routes (auth, doctor listing, health probes) are
exempted via ``_CONSENT_BYPASS`` so unauthenticated endpoints aren't
blocked.

Failure mode
------------
The middleware **fails open**: if the consent check itself errors (DB
timeout, malformed UUID), the request proceeds and a warning is logged.
This ensures a transient infrastructure issue doesn't lock patients out
of their own data.
"""

from __future__ import annotations

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

log = structlog.get_logger()

_CONSENT_PATH_PREFIX = "/api/patients/"

_CONSENT_BYPASS: set[str] = {
    "/api/auth/",
    "/api/doctors/",
    "/api/specialties/",
    "/api/hospitals/",
    "/health",
    "/live",
    "/ready",
}


def _requires_consent(path: str) -> bool:
    if any(path.startswith(bp) for bp in _CONSENT_BYPASS):
        return False
    return path.startswith(_CONSENT_PATH_PREFIX)


def _extract_patient_id(path: str) -> str | None:
    """Extract UUID segment from /api/patients/{uuid}/... paths."""
    parts = path.split("/")
    # path looks like ['', 'api', 'patients', '<uuid>', ...]
    if len(parts) >= 4:
        return parts[3]
    return None


class ConsentMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        if _requires_consent(request.url.path):
            patient_id_str = _extract_patient_id(request.url.path)
            if patient_id_str:
                try:
                    import uuid
                    from sqlalchemy import select
                    from app.database import AsyncSessionLocal
                    from app.models.consent import Consent

                    patient_id = uuid.UUID(patient_id_str)
                    async with AsyncSessionLocal() as db:
                        row = (
                            await db.execute(
                                select(Consent).where(
                                    Consent.patient_id == patient_id,
                                    Consent.purpose == "medical_care",
                                    Consent.is_active.is_(True),
                                )
                            )
                        ).scalar_one_or_none()

                    if not row:
                        return JSONResponse(
                            status_code=403,
                            content={"detail": "Active medical_care consent required"},
                        )
                except ValueError:
                    pass  # invalid UUID in path — let the route handle it
                except Exception as exc:
                    log.warning("consent_check_failed", error=str(exc))
                    # fail open — do not block on DB errors

        response: Response = await call_next(request)
        return response
