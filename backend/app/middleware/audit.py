"""Audit middleware — write-once compliance log for patient-data access.

Intercepts every response to ``/api/patients/*`` and writes a structured
log line **and** a database row to the ``audit_logs`` table.  The DB
write is best-effort: if it fails (e.g. database is unreachable) the
request is not blocked — the structured log line still captures the
event, and a warning is emitted.

The ``request_id`` written to the audit row comes from
``RequestIDMiddleware``, so audit entries can be joined with application
logs for incident investigation.
"""

from __future__ import annotations

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

log = structlog.get_logger()

_AUDIT_PATH_PREFIX = "/api/patients/"


class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        response: Response = await call_next(request)

        if request.url.path.startswith(_AUDIT_PATH_PREFIX):
            user_id: str | None = getattr(request.state, "user_id", None)
            request_id: str | None = getattr(request.state, "request_id", None)

            log.info(
                "audit_event",
                method=request.method,
                path=request.url.path,
                user_id=user_id,
                request_id=request_id,
                status_code=response.status_code,
            )

            try:
                from app.database import AsyncSessionLocal
                from app.models.audit_log import AuditLog
                import uuid

                rid: uuid.UUID | None = None
                if request_id:
                    try:
                        rid = uuid.UUID(request_id)
                    except ValueError:
                        pass

                async with AsyncSessionLocal() as db:
                    entry = AuditLog(
                        user_id=uuid.UUID(user_id) if user_id else None,
                        action=f"{request.method} {request.url.path}",
                        resource_type="patient",
                        ip_address=request.client.host if request.client else None,
                        user_agent=request.headers.get("user-agent"),
                        request_id=rid,
                    )
                    db.add(entry)
                    await db.commit()
            except Exception as exc:
                log.warning("audit_db_write_failed", error=str(exc))

        return response
