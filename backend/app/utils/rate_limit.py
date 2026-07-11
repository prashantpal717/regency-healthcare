"""Fixed-window rate limiting for auth-sensitive endpoints.

QA audit 2026-07 flagged unthrottled registration/login/OTP/booking flows
as brute-forceable. Booking spam is already handled by
``app.services.booking_guard`` (active-booking cap); this module closes the
remaining gap for the auth surface: register, login, OTP send/verify, and
forgot-password.

Built on the existing :mod:`app.redis_client` (real Redis in production,
an in-process fallback in dev) — no new dependency. Keyed per client IP
since these endpoints are unauthenticated by definition.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status

from app.redis_client import get_redis


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def rate_limit(bucket: str, max_requests: int, window_seconds: int):
    """Return a FastAPI dependency enforcing ``max_requests`` per ``window_seconds``.

    Raises 429 once the client IP exceeds the cap within the current window.
    The counter is a single Redis key (``ratelimit:{bucket}:{ip}``) with its
    TTL set on the first hit of each window — a standard fixed-window
    limiter (simple, not perfectly smooth at window boundaries, but a large
    improvement over no limiting at all for this app's scale).
    """

    async def _dependency(request: Request, redis=Depends(get_redis)) -> None:
        key = f"ratelimit:{bucket}:{_client_ip(request)}"
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_seconds)
        if count > max_requests:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Too many requests. Please wait a while before trying again.",
            )

    return _dependency
