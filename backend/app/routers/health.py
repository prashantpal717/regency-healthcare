"""Health-check and readiness probe endpoints.

Three endpoints for infrastructure monitoring:

- ``GET /health`` — deep check: DB connectivity, Redis connectivity,
  current AI mode.  Returns ``"ok"`` or ``"degraded"``.
- ``GET /live``   — liveness probe: always returns ``{"status": "ok"}``.
  Used by container orchestrators to confirm the process is alive.
- ``GET /ready``  — readiness probe: returns 200 if the database is
  reachable, 503 otherwise.  Used to gate traffic during startup.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter
from sqlalchemy import text

from app.config import settings
from app.database import AsyncSessionLocal

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, Any]:
    db_ok = False
    redis_ok = False

    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        pass

    if settings.redis_enabled:
        try:
            import redis.asyncio as aioredis

            r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            await r.ping()
            await r.aclose()
            redis_ok = True
        except Exception:
            pass

    return {
        "status": "ok" if db_ok else "degraded",
        "db": "ok" if db_ok else "error",
        "redis": "ok" if redis_ok else ("disabled" if not settings.redis_enabled else "error"),
        "ai_mode": settings.ai_mode,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready() -> dict[str, Any]:
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ok"}
    except Exception as exc:
        from fastapi import HTTPException

        raise HTTPException(status_code=503, detail="Database not ready") from exc
