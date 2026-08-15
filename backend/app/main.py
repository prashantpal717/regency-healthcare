"""FastAPI application factory and lifespan management.

This module is the *only* place that:
    - Builds the FastAPI app instance.
    - Registers middleware (request-id, audit, consent, CORS).
    - Mounts every router under the ``/api`` prefix.
    - Configures structured logging once per process.
    - Verifies external dependencies (DB, Redis) on startup.
    - Starts and stops the APScheduler used for background metric jitter.

Lifespan order matters:
    1. Configure logging (so subsequent log calls are formatted properly).
    2. Verify the database is reachable (fail loudly if not — there is
       nothing useful the app can do without a DB).
    3. Try Redis — non-fatal; the app degrades gracefully via the
       in-memory fallback in :mod:`app.redis_client`.
    4. Start the APScheduler.
    5. Yield → app accepts traffic.
    6. On shutdown: stop scheduler, dispose engine, log clean exit.

Why a factory?
    `create_app()` makes it possible to spin up isolated app instances in
    tests with overrides (different DB URL, fake Redis, monkeypatched
    services) without touching module-level state.
"""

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
    """Wire up structlog with environment-appropriate rendering.

    Dev → pretty console output (colour, key=value).
    Anything else → JSON renderer suitable for log shippers.
    """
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
    """Startup / shutdown coroutine attached to the FastAPI app.

    Verifies infrastructure prerequisites and starts background workers,
    yielding control to the framework once the app is ready to serve
    traffic.

    Failure modes:
        - DB unreachable    → re-raises (app fails to start).
        - Redis unreachable → warning log; features degrade.
    """
    _configure_logging()

    log.info(
        "startup",
        ai_mode=settings.ai_mode,
        env=settings.APP_ENV,
        emergency_phone=settings.EMERGENCY_PHONE,
    )

    # ── Database — fatal if down ──────────────────────────────────────────
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        log.info("db_connected")
    except Exception as exc:
        log.error("db_connection_failed", error=str(exc))
        raise

    # ── Redis — optional ──────────────────────────────────────────────────
    # OTP cache and rate-limiting fall back to in-process implementations
    # when Redis is missing (see app.redis_client._MemoryRedis). Suitable
    # for single-worker dev only.
    if settings.redis_enabled:
        try:
            import redis.asyncio as aioredis

            r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            await r.ping()
            await r.aclose()
            log.info("redis_connected")
        except Exception as exc:
            log.warning(
                "redis_unavailable",
                error=str(exc),
                note="Redis features (OTP cache, rate-limiting) are disabled",
            )
    else:
        log.warning(
            "redis_disabled",
            note="Set REDIS_URL in .env to enable Redis features",
        )

    # ── Background jobs ───────────────────────────────────────────────────
    # Tiny APScheduler that jitters in-memory operations metrics so the
    # ops dashboard "feels alive" between manual refreshes.
    from app.tasks.feedback_lifecycle import register_feedback_lifecycle
    from app.tasks.hr_alerts import register_hr_alerts
    from app.tasks.ipd_edd_reminder import register_ipd_edd_reminder
    from app.tasks.ipd_room_rent_accrual import register_ipd_room_rent_accrual
    from app.tasks.leave_accrual import register_leave_accrual
    from app.tasks.metrics_jitter import start_scheduler, stop_scheduler
    from app.tasks.opd_materialiser import register_opd_materialiser
    from app.tasks.queue_keepalive import register_queue_keepalive
    from app.tasks.voice_analytics_drain import register_voice_analytics
    from app.tasks.whatsapp_analytics_drain import register_whatsapp_analytics
    from app.tasks.whatsapp_dispatch import register_whatsapp_dispatch
    from app.tasks.whatsapp_outbound import register_whatsapp_outbound
    from app.tasks.whatsapp_reminders import register_whatsapp_reminders
    from app.tasks.whatsapp_retention import register_whatsapp_retention

    scheduler = start_scheduler()  # noqa: F841 — kept in scope for lifetime
    # M19.9 P2B — keep the OPD-session booking horizon rolling forward.
    register_opd_materialiser(scheduler)
    # M19.9 P2D — periodic ETA re-anchor for late-running ACTIVE sessions.
    register_queue_keepalive(scheduler)
    # HR S2 — daily leave-balance accrual (idempotent current-year top-up).
    register_leave_accrual(scheduler)
    # HR P3.S5 — daily scan: licence expiry, credentialing re-verify, CME shortfall.
    register_hr_alerts(scheduler)
    # Aria-Voice Phase 3 — post-call analytics sweeper (offline-first safety net).
    register_voice_analytics(scheduler)
    # Aria-on-WhatsApp Phase 3 — T-2h/T-30m/T-15m no-show reminder sweep.
    register_whatsapp_reminders(scheduler)
    # Aria-on-WhatsApp Phase 5 — billing / refill / pharmacy-ready reminder sweep.
    register_whatsapp_outbound(scheduler)
    # Aria-on-WhatsApp Phase 6 — daily DPDP retention purge of WhatsApp message logs.
    register_whatsapp_retention(scheduler)
    # Aria-on-WhatsApp Phase 6 — background outbound dispatch worker (drains the send queue).
    register_whatsapp_dispatch(scheduler)
    # Aria-on-WhatsApp Phase 7 — conversation stitching + analytics pass. Also
    # the only thing that closes conversations whose 24h Meta window lapsed.
    register_whatsapp_analytics(scheduler)
    # IPD portal Phase 3 (G7) — nightly room-rent accrual from open bed_assignments.
    register_ipd_room_rent_accrual(scheduler)
    # IPD portal Phase 3 — daily EDD reminder for admissions discharging today.
    register_ipd_edd_reminder(scheduler)
    # Feedback ecosystem Phase 0 — invitation remind/expire lifecycle sweep.
    register_feedback_lifecycle(scheduler)

    # ── Aria knowledge base warm-up ───────────────────────────────────────
    # Parse the markdown chunks once at startup so the first user request
    # doesn't pay the parse cost. Logs the resolved path + chunk count so
    # operators can immediately spot a misconfigured ARIA_KNOWLEDGE_PATH.
    try:
        from app.aria import retriever as aria_retriever
        diag = aria_retriever.diagnostics()
        if diag["chunks_loaded"] > 0:
            log.info(
                "aria_knowledge_loaded",
                chunks=diag["chunks_loaded"],
                path=diag["knowledge_path_resolved"],
                openai=bool(settings.OPENAI_API_KEY),
            )
        else:
            log.warning(
                "aria_knowledge_missing",
                configured_path=diag["knowledge_path_configured"],
                note="Aria will respond with helpline fallback only",
            )
    except Exception as exc:
        # Missing langchain dep or malformed knowledge file — don't crash
        # the whole app on startup. Aria will fall back to scope guard.
        log.warning("aria_warmup_failed", error=str(exc))

    yield  # ── Server is now serving requests ─────────────────────────────

    # ── Shutdown ──────────────────────────────────────────────────────────
    stop_scheduler()
    await engine.dispose()
    log.info("shutdown")


def create_app() -> FastAPI:
    """Build and return a fully configured FastAPI app.

    Middleware order (outermost → innermost):
        1. CORSMiddleware      — must be first so preflight responses get
                                 the right headers even when later layers
                                 reject the request.
        2. RequestIDMiddleware — stamps an X-Request-ID into the request
                                 context and response.
        3. AuditMiddleware     — writes structured audit logs of mutating
                                 endpoints.
        4. ConsentMiddleware   — enforces patient consent grants on
                                 selected routes.

    Note: Starlette applies middleware in *reverse* order of `add_middleware`
    calls — the last `add_middleware` call ends up outermost. Read the
    block below from bottom to top to match request order.
    """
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

    # Read these bottom-up to follow request flow.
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
    """Attach every domain router to the application.

    Imports are local to keep startup fast and to avoid circular-import
    surprises. Each router carries its own ``prefix`` (e.g. ``/api/auth``)
    so this function never has to know route shapes.
    """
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
        grievance,
        lab_reports,
        lab_portal,
        ipd_admissions,
        ot,
        nurse_portal,
        prescriptions,
        billing,
        notifications,
        pharmacy,
        caregivers,
        sessions,
        front_desk,
        billing_config,
        billing_portal,
        billing_claims,
        hr,
        employee,
        payroll,
        credentialing,
        rostering,
        duty,
        locum,
        nabh,
        recruitment,
        hr_copilot,
        performance,
        training,
        onboarding,
        reimbursement,
        loan,
        exit_,
        attrition,
        blood_bank,
        inventory_portal,
        analytics,
        voice,
        whatsapp,
        whatsapp_analytics,
        feedback,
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
    app.include_router(grievance.router)
    app.include_router(lab_reports.router)
    app.include_router(lab_portal.router)  # L1 Lab & Pathology portal (staff ops)
    app.include_router(ipd_admissions.router)  # Nurse-portal Phase 0 — IPD beds/admissions
    app.include_router(ot.router)  # IPD portal Phase 3 — slim OT slate (D8)
    app.include_router(nurse_portal.router)  # Nurse-portal Phase 1 — ward board + vitals
    app.include_router(prescriptions.router)
    app.include_router(billing.router)
    app.include_router(notifications.router)
    app.include_router(pharmacy.router)
    app.include_router(caregivers.router)
    app.include_router(sessions.router)  # M19.9 P2D — OPD live tracker SSE
    app.include_router(front_desk.router)  # M19.10 Front Desk Portal
    app.include_router(billing_config.router)  # E2 Billing tariff/payer config
    app.include_router(billing_portal.router)  # E4 Billing desk (accounts/collect)
    app.include_router(billing_claims.router)  # E6 Insurance/TPA claims
    app.include_router(hr.router)  # HR programme S1 — HR admin (Employee Master)
    app.include_router(employee.router)  # HR programme S1 — Employee Self-Service
    app.include_router(payroll.router)  # HR programme S3 — Payroll engine
    app.include_router(credentialing.router)  # HR programme P3.S1 — Credentialing & Privileging
    app.include_router(rostering.router)  # HR programme P3.S2 — Clinical rostering & skill-mix safety
    app.include_router(duty.oncall_router)  # HR programme P3.S3 — On-call duty rota
    app.include_router(duty.cme_router)  # HR programme P3.S3 — CME/CPD tracking
    app.include_router(locum.router)  # HR programme P3.S4 — Locum / contract management
    app.include_router(nabh.router)  # HR programme A3 — NABH HRM evidence pack
    app.include_router(recruitment.router)  # HR programme — Recruitment/ATS (AI resume parsing, HITL)
    app.include_router(hr_copilot.router)  # HR programme — HR Copilot (advisory, read-only AI)
    app.include_router(performance.hr_router)  # HR programme Phase 2 — Performance/PMS (HR/manager)
    app.include_router(performance.ess_router)  # HR programme Phase 2 — Performance/PMS (ESS self-review)
    app.include_router(training.hr_router)  # HR programme Phase 2 — Training/L&D (catalogue/sessions)
    app.include_router(training.ess_router)  # HR programme Phase 2 — Training/L&D (ESS my-training)
    app.include_router(onboarding.hr_router)  # HR programme Phase 2 — Onboarding (pre-join → employee)
    app.include_router(reimbursement.ess_router)  # HR programme Phase 2 — Reimbursements (ESS claims)
    app.include_router(reimbursement.hr_router)  # HR programme Phase 2 — Reimbursements (HR/finance review)
    app.include_router(loan.ess_router)  # HR programme Phase 2 — Loans (ESS request/track)
    app.include_router(loan.hr_router)  # HR programme Phase 2 — Loans (HR/finance approve/disburse)
    app.include_router(exit_.hr_router)  # HR programme Phase 2 — Exit + auto-FnF (lifecycle capstone)
    app.include_router(attrition.hr_router)  # HR programme Phase 2 — Attrition prediction (AI + HITL)
    app.include_router(blood_bank.router)  # Blood Bank portal (Phase 1) — donors/inventory
    app.include_router(inventory_portal.router)  # Inventory portal (Phase 1) — non-drug supply chain
    app.include_router(analytics.router)  # AI Analytics platform (M1) — leadership chat scaffolding
    app.include_router(voice.router)  # Aria-Voice Command Centre — call logs/transcripts/analytics/health
    app.include_router(whatsapp.router)  # Aria-on-WhatsApp Phase 1 — Meta Cloud API webhook foundation
    app.include_router(whatsapp_analytics.router)  # Phase 7 — WhatsApp Command Centre dashboard reads
    app.include_router(feedback.admin_router)  # Feedback ecosystem Phase 0 — admin survey-builder
    app.include_router(feedback.public_router)  # Feedback ecosystem Phase 0 — tokenised survey flow
    app.include_router(feedback.employee_router)  # Feedback ecosystem Phase 3 — ESS surveys + recognition
    app.include_router(feedback.doctor_router)  # Feedback ecosystem Phase 4 — ops-flags + digest
    app.include_router(feedback.xm_router)  # Feedback ecosystem Phase 5 — leadership XM centre


# Module-level app instance — `uvicorn app.main:app` finds this.
app = create_app()
