"""Request-ID middleware — correlation identifier for every HTTP request.

Assigns a UUID-v4 to each inbound request (or honours a client-supplied
``X-Request-ID`` header if present).  The ID is:

1. Stored on ``request.state.request_id`` for downstream middleware and
   route handlers to read.
2. Bound to the structlog context (``request_id``, ``method``, ``path``)
   so every log line emitted during the request lifecycle carries it.
3. Echoed back to the client as the ``X-Request-ID`` response header.

Ordering
--------
This middleware is added **last** in the middleware stack
(``main.py``'s ``create_app``), which means it runs **first** on
inbound requests (Starlette middleware is LIFO).  That guarantees every
subsequent middleware and route handler has a request ID available.
"""

from __future__ import annotations

import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

log = structlog.get_logger()


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Injects X-Request-ID (UUID v4) into every request and response.
    Binds request_id to structlog context for the full request lifecycle.
    """

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id

        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
        )

        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response
