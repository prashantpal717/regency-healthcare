"""Redis connection management with automatic in-memory fallback.

Provides a single FastAPI dependency — ``get_redis()`` — that yields a
Redis-compatible async client.  Two backends exist:

+---------------------+--------------------------------------------------+
| Backend             | When selected                                    |
+=====================+==================================================+
| ``redis.asyncio``   | ``REDIS_URL`` is set **and** the ``redis``       |
|                     | package is installed.                             |
+---------------------+--------------------------------------------------+
| ``_MemoryRedis``    | Either condition above is missing.               |
+---------------------+--------------------------------------------------+

The fallback is intentionally limited (single-worker, non-persistent) so
that local ``make dev`` works without Docker while production always uses
real Redis.

Connection pooling
------------------
Real Redis connections come from a module-level ``ConnectionPool`` (max 20
connections, decode_responses on).  The pool is created lazily on first
call and reused for the lifetime of the process — callers never manage
connections directly.
"""

from __future__ import annotations

import asyncio
import time
from typing import AsyncIterator

import structlog

from app.config import settings

log = structlog.get_logger()


class _MemoryRedis:
    """Minimal async Redis-compatible client backed by an in-process dict."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[str, float | None]] = {}  # key → (value, expires_at)
        self._lock = asyncio.Lock()

    def _is_alive(self, expires_at: float | None) -> bool:
        if expires_at is None:
            return True
        return time.monotonic() < expires_at

    async def setex(self, key: str, ttl: int, value: str) -> None:
        async with self._lock:
            self._store[key] = (value, time.monotonic() + ttl)

    async def get(self, key: str) -> str | None:
        async with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            value, expires_at = entry
            if not self._is_alive(expires_at):
                del self._store[key]
                return None
            return value

    async def delete(self, *keys: str) -> int:
        async with self._lock:
            removed = 0
            for k in keys:
                if k in self._store:
                    del self._store[k]
                    removed += 1
            return removed

    async def incr(self, key: str) -> int:
        """Atomically increment a counter, creating it at 1 if absent/expired.

        Mirrors ``redis.asyncio.Redis.incr`` — used by the rate-limit
        dependency (:mod:`app.utils.rate_limit`). Doesn't touch any existing
        TTL; pair with :meth:`expire` on the first increment of a window.
        """
        async with self._lock:
            entry = self._store.get(key)
            if entry is not None and self._is_alive(entry[1]):
                value = int(entry[0]) + 1
                self._store[key] = (str(value), entry[1])
            else:
                value = 1
                self._store[key] = (str(value), None)
            return value

    async def expire(self, key: str, ttl: int) -> None:
        """Set (or refresh) a TTL on an existing key. No-op if absent."""
        async with self._lock:
            entry = self._store.get(key)
            if entry is not None:
                self._store[key] = (entry[0], time.monotonic() + ttl)

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        pass


_memory_redis: _MemoryRedis | None = None


def _get_memory_redis() -> _MemoryRedis:
    global _memory_redis
    if _memory_redis is None:
        _memory_redis = _MemoryRedis()
        log.warning(
            "redis_fallback_active",
            note="Using in-memory OTP store — not suitable for multi-worker production",
        )
    return _memory_redis


# ── Real Redis pool ───────────────────────────────────────────────────────────
try:
    import redis.asyncio as aioredis
    _HAS_REDIS = True
except ImportError:
    _HAS_REDIS = False

_pool: "aioredis.ConnectionPool | None" = None  # type: ignore[name-defined]


def get_pool() -> "aioredis.ConnectionPool":  # type: ignore[name-defined]
    global _pool
    if _pool is None:
        _pool = aioredis.ConnectionPool.from_url(  # type: ignore[attr-defined]
            settings.REDIS_URL, decode_responses=True, max_connections=20
        )
    return _pool


def get_redis_client():
    """Return a Redis-compatible client directly (no dependency-injection).

    :func:`get_redis` is an async-generator FastAPI dependency, which a
    background job outside the request lifecycle cannot use. Scheduler tasks and
    fire-and-forget analytics work call this instead. Callers own closing a real
    client; the in-memory fallback is a shared singleton and needs no close.
    """
    if not settings.redis_enabled or not _HAS_REDIS:
        return _get_memory_redis()
    return aioredis.Redis(connection_pool=get_pool())  # type: ignore[attr-defined]


async def get_redis() -> AsyncIterator:
    """FastAPI dependency that yields a Redis-compatible client.

    Returns a real Redis connection when REDIS_URL is configured, otherwise
    returns the in-memory fallback so all callers work without changes.
    """
    client = get_redis_client()
    if not settings.redis_enabled or not _HAS_REDIS:
        yield client
        return
    try:
        yield client
    finally:
        await client.aclose()
