from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import settings
from app.database import AsyncSessionLocal, engine


def _configure_logging() -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer()
            if settings.is_development
            else structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(settings.LOG_LEVEL)
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
    )


log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[type-arg]
    _configure_logging()

    log.info(
        "startup",
        ai_mode=settings.ai_mode,
        env=settings.APP_ENV,
        emergency_phone=settings.EMERGENCY_PHONE,
    )

    # Verify DB
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        log.info("db_connected")
    except Exception as exc:
        log.error("db_connection_failed", error=str(exc))
        raise

    # Verify Redis (optional — OTP caching and rate-limiting degrade gracefully
    # when Redis is unavailable, but the server still starts)
    if settings.redis_enabled:
        try:
            import redis.asyncio as aioredis

            r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            await r.ping()
            await r.aclose()
            log.info("redis_connected")
        except Exception as exc:
            log.warning("redis_unavailable", error=str(exc),
                        note="Redis features (OTP cache, rate-limiting) are disabled")
    else:
        log.warning("redis_disabled",
                    note="Set REDIS_URL in .env to enable Redis features")

    # Start APScheduler
    from app.tasks.metrics_jitter import start_scheduler, stop_scheduler

    scheduler = start_scheduler()

    yield

    # Shutdown
    stop_scheduler()
    await engine.dispose()
    log.info("shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Regency Healthcare API",
        description="AI-powered patient experience platform — Kanpur · Lucknow · Gorakhpur",
        version="1.0.0",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    from app.middleware.request_id import RequestIDMiddleware
    from app.middleware.audit import AuditMiddleware
    from app.middleware.consent import ConsentMiddleware

    app.add_middleware(ConsentMiddleware)
    app.add_middleware(AuditMiddleware)
    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    _mount_routers(app)
    return app


def _mount_routers(app: FastAPI) -> None:
    from app.routers import (
        health,
        auth,
        patients,
        doctors,
        doctor_portal,
        specialties,
        hospitals,
        appointments,
        records,
        aria,
        operations,
        copilot,
        grievance,
    )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(patients.router)
    app.include_router(doctors.router)
    app.include_router(doctor_portal.router)
    app.include_router(specialties.router)
    app.include_router(hospitals.router)
    app.include_router(appointments.router)
    app.include_router(records.router)
    app.include_router(aria.router)
    app.include_router(operations.router)
    app.include_router(copilot.router)
    app.include_router(grievance.router)


app = create_app()
