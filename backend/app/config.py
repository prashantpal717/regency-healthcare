"""Application configuration loaded from environment variables.

This module defines the single source of truth for runtime configuration.
Settings are read from a `.env` file at startup (or process environment) via
`pydantic-settings`, validated, and exposed through the cached `settings`
singleton.

Why a single settings object?
    Routers, services, and middleware import `settings` directly rather than
    re-reading the environment, so a misconfigured deployment fails loudly at
    startup instead of silently at request time.

Environment variables
---------------------
DATABASE_URL
    SQLAlchemy async URL. Defaults to a local SQLite file so the server can
    start without an external Postgres. In production set
    ``postgresql+asyncpg://...``.
REDIS_URL
    Optional Redis URL. When empty, OTP caching and rate limiting fall back
    to in-process stubs (see :mod:`app.redis_client`). Empty in dev is fine.
MEILISEARCH_URL / MEILISEARCH_KEY
    Search backend used by `/api/search` and doctor/patient lookups.
JWT_SECRET / JWT_ALGORITHM / ACCESS_TOKEN_EXPIRE_MINUTES / REFRESH_TOKEN_EXPIRE_DAYS
    Auth signing parameters. ``JWT_SECRET`` is validated to be ≥ 32 chars to
    prevent accidental use of trivial dev secrets in production.
ANTHROPIC_API_KEY
    When unset, the AI layer (:mod:`app.ai`) switches to ``DemoClient`` which
    returns deterministic canned responses. This keeps the MVP runnable
    without paid credentials.
APP_ENV
    "development" enables debug formatting, pretty logs, and CORS to
    localhost:3000. Anything else is treated as production-ish.
LOG_LEVEL
    Standard Python log level name (``DEBUG`` / ``INFO`` / ``WARNING`` ...).
CORS_ORIGINS
    Comma-separated list of allowed browser origins.
EMERGENCY_PHONE
    Surfaced to the patient AI chatbot (Aria) for emergency triage prompts.

Usage
-----
>>> from app.config import settings
>>> settings.DATABASE_URL
'sqlite+aiosqlite:///./regency.db'
>>> settings.ai_mode
'demo'
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly-typed runtime configuration.

    Values are populated from (in order of precedence) actual environment
    variables, then a `.env` file at the working directory. Unknown keys in
    `.env` are ignored so adding new vars never breaks startup.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ── Database ──────────────────────────────────────────────────────────
    # Defaults to a local SQLite file so `uvicorn app.main:app` works on a
    # fresh checkout without spinning up Postgres.
    DATABASE_URL: str = "sqlite+aiosqlite:///./regency.db"

    # ── Redis ─────────────────────────────────────────────────────────────
    # Optional. Features that need it (OTP cache, rate limiting) degrade
    # gracefully when not available. Set to empty string to disable entirely.
    REDIS_URL: str = ""

    # ── Search ────────────────────────────────────────────────────────────
    MEILISEARCH_URL: str = "http://localhost:7700"
    MEILISEARCH_KEY: str = "regency_meili_dev"

    # ── Auth ──────────────────────────────────────────────────────────────
    # JWT_SECRET is required and must be at least 32 characters; the
    # validator below blocks startup if a weak secret slips into prod.
    JWT_SECRET: str = "dev_secret_change_this_in_production_abcdef1234567890"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440      # 24 hours
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # ── AI ────────────────────────────────────────────────────────────────
    # When empty, the AI client factory in app.ai returns DemoClient instead
    # of AnthropicClient. See app/ai/__init__.py.
    ANTHROPIC_API_KEY: str = ""

    # ── Aria (OpenAI) ─────────────────────────────────────────────────────
    # Aria runs on OpenAI GPT-4o-mini via LangGraph (vectorless BM25 RAG).
    # When OPENAI_API_KEY is empty the chatbot returns deterministic
    # helpline-fallback responses so the platform stays usable in dev.
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-5-nano"
    # Reasoning models (gpt-5 / o-series) spend part of the completion budget
    # on hidden reasoning tokens, so this cap must cover reasoning + the ~120-word
    # reply. 200 was too low — it left nothing for the visible answer and every
    # generation silently fell back to the raw-KB offline stub.
    ARIA_MAX_TOKENS: int = 512
    # Only applied to classic chat models. gpt-5 / o-series reject non-default
    # temperature, so :func:`app.aria.nodes._output_kwargs` omits it for them.
    ARIA_TEMPERATURE: float = 0.3
    # Path is resolved relative to the backend project root when not absolute.
    ARIA_KNOWLEDGE_PATH: str = "knowledge_base/regency_knowledge.md"

    # ── AI Analytics platform (leadership chat) ───────────────────────────
    # Model-config seam for the multi-agent leadership-analytics platform.
    # The MVP runs on OpenAI against the LOCAL SYNTHETIC SQLite DB only;
    # production swaps the provider to an in-region Bedrock config (P1). The
    # guard in app/analytics/guards.py FAILS CLOSED if a provider that is not
    # in ANALYTICS_REAL_DATA_PROVIDERS is pointed at a non-synthetic (real)
    # database — this is how Section 2's data-residency principle is enforced
    # in code rather than by convention.
    ANALYTICS_LLM_PROVIDER: str = "openai"        # "openai" (dev) | "bedrock" (prod)
    ANALYTICS_LLM_MODEL: str = ""                  # empty → falls back to OPENAI_MODEL
    # Explicitly marks the connected database as SYNTHETIC/seeded (not real
    # PHI/financial/HR). Fail-closed default is False (assume real): the MVP
    # and CI set this True to permit the OpenAI dev path. A local SQLite DB is
    # also treated as synthetic by the guard regardless of this flag.
    ANALYTICS_SYNTHETIC_DATA: bool = False
    # Production in-region target (wired in P1; recorded now so /health can
    # report the intended geography even from the MVP).
    ANALYTICS_BEDROCK_REGION: str = "ap-south-1"
    # Providers permitted to run against REAL (non-synthetic) data. OpenAI is
    # deliberately excluded: real PHI/financial/HR data must use in-region
    # inference. Comma-separated for forward-compatibility.
    ANALYTICS_REAL_DATA_PROVIDERS: str = "bedrock"

    # ── Dual-mode scheduling (M19.9 P2) ───────────────────────────────────
    # Rolling window (number of most-recent completed consultations) the
    # OPD ETA engine averages to predict a token's visit time. Until a
    # doctor has at least ETA_MIN_SAMPLES completions, the cold-start
    # default (10 min, on doctor_analytics) is used instead of the average.
    ETA_ROLLING_WINDOW: int = 50
    ETA_MIN_SAMPLES: int = 5
    ETA_DEFAULT_MINUTES: float = 10.0
    # How many days ahead OPD sessions are materialised + bookable.
    OPD_SESSION_WINDOW_DAYS: int = 14

    # Feedback ecosystem Phase 2 — survey-fatigue governor: at most one
    # survey per patient per window, across ALL trigger rules. The IPD
    # discharge instrument bypasses this cap (and supersedes pending
    # micro-surveys). 0 disables the global cap. Patients only — employee
    # cycles (pulse/scorecard) are paced by their own cadence gates.
    FEEDBACK_GLOBAL_CAP_DAYS: int = 7

    # Feedback ecosystem Phase 3 — k-anonymity floor for employee-feedback
    # aggregates (pulse / eNPS / scorecards): department rows with fewer
    # responses than this are suppressed in every summary endpoint.
    FEEDBACK_K_MIN: int = 5

    # ── Booking controls (anti-fake / no-show — M19.9-FIX6) ──────────────
    # A patient may hold at most BOOKING_ACTIVE_CAP active upcoming
    # appointments (OPD tokens + Teleconsult slots combined) dated within
    # the next BOOKING_WINDOW_DAYS. Beyond that, online booking is blocked.
    BOOKING_ACTIVE_CAP: int = 3
    BOOKING_WINDOW_DAYS: int = 7
    # A patient with >= NOSHOW_BLOCK_THRESHOLD no-shows in the last
    # NOSHOW_WINDOW_DAYS is soft-blocked from *online* booking (front-desk
    # walk-ins remain allowed).
    NOSHOW_BLOCK_THRESHOLD: int = 3
    NOSHOW_WINDOW_DAYS: int = 7
    # Seconds a phone stays "verified" after OTP, to complete a booking.
    BOOKING_VERIFY_TTL: int = 300

    # ── Auth rate limits (per client IP; QA audit 2026-07) ───────────────
    # Fixed-window caps via app.utils.rate_limit — see that module for the
    # Redis-backed implementation (works with the in-memory dev fallback).
    RATE_LIMIT_REGISTER_MAX: int = 5
    RATE_LIMIT_REGISTER_WINDOW_S: int = 3600
    RATE_LIMIT_LOGIN_MAX: int = 10
    RATE_LIMIT_LOGIN_WINDOW_S: int = 900
    RATE_LIMIT_OTP_MAX: int = 8
    RATE_LIMIT_OTP_WINDOW_S: int = 600
    RATE_LIMIT_PW_RESET_MAX: int = 5
    RATE_LIMIT_PW_RESET_WINDOW_S: int = 3600

    # ── App-wide ──────────────────────────────────────────────────────────
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: str = "http://localhost:3000"
    # Verified Regency Central Emergency Trauma Hotline (per institutional
    # registry REG-RAW-DATA-2026-V1). Kept distinct from the OPD appointment
    # line 92-2805-2805 which is documented in the knowledge base.
    EMERGENCY_PHONE: str = "0512-308111"

    # ── Aria-Voice telephony agent (Command Centre) ──────────────────────
    # Shared secret the voicebot sidecar presents on the internal call-ingest
    # endpoints (X-Voice-Ingest-Secret header). Both processes read it from the
    # same .env. Empty in dev fails those endpoints closed (503) rather than
    # leaving them open — set a real value to enable call logging.
    VOICE_INGEST_SECRET: str = ""
    # Salt for the one-way SHA-256 of caller numbers (repeat-caller detection
    # without storing the raw MSISDN). DPDP Act 2023 data-minimisation.
    VOICE_CALLER_HASH_SALT: str = "regency_voice_dev_salt_change_me"
    # Consent policy version stamped on a call when the caller consents to
    # recording/processing (mirrors the patient-consent policy_version field).
    VOICE_CONSENT_POLICY_VERSION: str = "voice-v1-2026-06"

    # ── Aria-Voice post-call analytics (Phase 3) ─────────────────────────
    # Offline-first pipeline. With VOICE_ANALYTICS_MODEL empty it runs the
    # deterministic rule-based analyser only (zero setup). Set it to a local
    # Ollama tag (e.g. "qwen2.5:3b") to upgrade quality — on-device only, so
    # caller transcripts never leave the machine (DPDP). OpenAI is never used
    # here, unlike Aria-Chat / leadership analytics.
    VOICE_ANALYTICS_ENABLED: bool = True
    VOICE_ANALYTICS_MODEL: str = ""                 # empty → rule-based only
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    VOICE_ANALYTICS_TIMEOUT_SECONDS: float = 20.0   # local-model hard cap
    # How often the sweeper drains pending analytics rows (the safety net
    # behind immediate post-call analysis).
    VOICE_ANALYTICS_INTERVAL_SECONDS: int = 20

    # ── Aria-on-WhatsApp (Phase 1 — webhook foundation) ───────────────────
    # Direct Meta WhatsApp Cloud API integration (no BSP). The webhook
    # receiver verifies every inbound POST with X-Hub-Signature-256, an
    # HMAC-SHA256 of the raw body keyed by WHATSAPP_APP_SECRET — empty
    # fails the endpoint closed (503), mirroring VOICE_INGEST_SECRET.
    WHATSAPP_APP_SECRET: str = ""
    # System User permanent access token for the Graph API (send + media).
    WHATSAPP_ACCESS_TOKEN: str = ""
    # The business phone number's Graph API numeric ID (not the MSISDN).
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_BUSINESS_ACCOUNT_ID: str = ""
    # Arbitrary string Meta echoes back on the GET verification handshake;
    # must match the value entered in the Meta App dashboard webhook config.
    WHATSAPP_WEBHOOK_VERIFY_TOKEN: str = ""
    WHATSAPP_API_VERSION: str = "v21.0"
    # How long an inbound Meta message_id is remembered for webhook-retry
    # dedupe (Meta retries undelivered-200 webhooks for up to a day).
    WHATSAPP_DEDUPE_TTL_SECONDS: int = 86400

    # ── Aria-on-WhatsApp (Phase 2 — identity linking + opt-in consent) ───
    # Policy-version tag stamped on every Consent(purpose="whatsapp_optin")
    # row, mirroring VOICE_CONSENT_POLICY_VERSION / DPDP_POLICY_VERSION.
    # Bump whenever the opt-in copy materially changes.
    WHATSAPP_OPTIN_POLICY_VERSION: str = "whatsapp-optin-v1-2026-06"
    # How long a "who is this for?" disambiguation prompt is remembered as
    # already-sent for a given wa_id, so a family number with no reply yet
    # doesn't get re-prompted on every subsequent inbound message.
    WHATSAPP_DISAMBIG_PROMPT_TTL_SECONDS: int = 3600

    # ── Aria-on-WhatsApp (Phase 3 — no-show prevention, the core ask) ────
    # Pre-approved Utility template (created in Meta Business Manager —
    # Phase 0, external setup) carrying two static Quick Reply buttons
    # ("Yes / हाँ", "No / नहीं") and a body with two text placeholders
    # ({{1}}=doctor name, {{2}}=appointment time). Quick Reply buttons on a
    # Template work outside the 24h session window, unlike an ad-hoc
    # Interactive message — required for a cold T-2h push.
    WHATSAPP_NOSHOW_TEMPLATE_NAME: str = "noshow_check_v1"
    WHATSAPP_NOSHOW_TEMPLATE_LANGUAGE: str = "en"
    # How far ahead of the appointment each step of the reminder cycle is
    # allowed to fire. The 15-minute scheduler tick catches each threshold
    # on its first pass at-or-inside the window, so these are upper bounds
    # (and self-healing after a delayed tick), not exact-minute alarms.
    WHATSAPP_NOSHOW_SEND_LEAD_MINUTES: int = 120
    WHATSAPP_NOSHOW_NUDGE_LEAD_MINUTES: int = 30
    WHATSAPP_NOSHOW_ESCALATE_LEAD_MINUTES: int = 15

    # ── Aria-on-WhatsApp (Phase 4 — conversational adapter) ──────────────
    # Meta's customer-service window: free-form replies are only allowed
    # for this long after the patient's most recent inbound message;
    # outside it the adapter must fall back to a template-only send.
    WHATSAPP_ARIA_SESSION_WINDOW_HOURS: int = 24
    # TTL for the per-wa_id conversation-turns cache (new Redis key
    # namespace, same Redis the rest of WhatsApp already uses — not new
    # infrastructure). Deliberately shorter than the 24h service window:
    # a reply that arrives after a long gap should start fresh context
    # rather than resurface a stale conversation, which also bounds how
    # long raw message text sits in Redis for DPDP retention purposes.
    WHATSAPP_ARIA_SESSION_TTL_SECONDS: int = 21600  # 6h
    # Mirrors aria_service._build_initial_state's hardcoded 8-turn slice
    # and AriaHistoryTurn's schema cap — kept identical across channels.
    WHATSAPP_ARIA_MAX_HISTORY_TURNS: int = 8
    # Hard cap on a single outbound bubble's length. Aria's own
    # ARIA_MAX_TOKENS already bounds typical generation size; this is a
    # defensive ceiling against a pathological response, not the normal case.
    WHATSAPP_ARIA_MAX_REPLY_CHARS: int = 1000
    # FAQ answer cache TTL — repeatable info questions ("visiting hours",
    # "where is Regency Lucknow") are answered once by the LLM and then
    # served from Redis for this long, saving generation tokens without
    # changing the reply's quality. 6h matches the conversation-history TTL
    # so cached copy never outlives a KB refresh by more than a shift.
    WHATSAPP_FAQ_CACHE_TTL_SECONDS: int = 21600  # 6h

    # ── Aria-on-WhatsApp (Phase 5 — remaining outbound use cases) ────────
    # Absolute base URL the authenticated patient portal is served from.
    # Used to turn an in-app relative ``action_url`` (e.g.
    # "/portal/lab-reports/{id}") into a tappable https link inside an
    # approved WhatsApp template. NO clinical content (test names, values,
    # diagnoses, specialties) ever goes in a WhatsApp body — only this deep
    # link, which inherits the portal's existing authentication (the single
    # highest-leverage DPDP control, per the blueprint). Empty leaves the
    # link relative (degraded, non-tappable) — set per environment, the same
    # fail-soft posture the other WHATSAPP_* credentials use when unset.
    WHATSAPP_PATIENT_PORTAL_BASE_URL: str = ""
    # Pre-approved Utility templates (created in Meta Business Manager —
    # Phase 0, external setup). Each carries a body whose only patient-data
    # placeholder is the secure deep link; report-ready intentionally has no
    # test-name/value placeholder at all, and appointment-confirmation
    # carries booking logistics (doctor / time / hospital) but never a
    # specialty or diagnosis.
    WHATSAPP_REPORT_READY_TEMPLATE_NAME: str = "report_ready_v1"
    WHATSAPP_REPORT_READY_TEMPLATE_LANGUAGE: str = "en"
    WHATSAPP_APPT_CONFIRMED_TEMPLATE_NAME: str = "appointment_confirmed_v1"
    WHATSAPP_APPT_CONFIRMED_TEMPLATE_LANGUAGE: str = "en"

    # ── Aria-on-WhatsApp (Phase 5 — sweep-driven outbound use cases) ─────
    # Pre-approved Utility templates for the three scheduler-driven reminders.
    # Billing carries the outstanding amount + a portal pay deep link; refill
    # and pharmacy-ready carry ONLY a deep link (drug names are sensitive and
    # never go in a WhatsApp body).
    WHATSAPP_BILLING_TEMPLATE_NAME: str = "billing_reminder_v1"
    WHATSAPP_BILLING_TEMPLATE_LANGUAGE: str = "en"
    WHATSAPP_REFILL_TEMPLATE_NAME: str = "refill_reminder_v1"
    WHATSAPP_REFILL_TEMPLATE_LANGUAGE: str = "en"
    WHATSAPP_PHARMACY_READY_TEMPLATE_NAME: str = "pharmacy_ready_v1"
    WHATSAPP_PHARMACY_READY_TEMPLATE_LANGUAGE: str = "en"

    # ── IPD portal Phase 3 (D6) — attendant updates, behind a dedicated flag
    # since the recipient is the admission's attendant contact, not the
    # patient's own WhatsApp number (no attendant portal exists to deep-link
    # into). Off by default; a hospital enables it only once the three
    # templates below are approved in Meta Business Manager. Bodies carry
    # ward/bed/admission-no logistics only — never a diagnosis.
    IPD_WHATSAPP_UPDATES_ENABLED: bool = False
    WHATSAPP_IPD_ADMIT_TEMPLATE_NAME: str = "ipd_admit_confirmed_v1"
    WHATSAPP_IPD_ADMIT_TEMPLATE_LANGUAGE: str = "en"
    WHATSAPP_IPD_TRANSFER_TEMPLATE_NAME: str = "ipd_transfer_notice_v1"
    WHATSAPP_IPD_TRANSFER_TEMPLATE_LANGUAGE: str = "en"
    WHATSAPP_IPD_DISCHARGE_READY_TEMPLATE_NAME: str = "ipd_discharge_ready_v1"
    WHATSAPP_IPD_DISCHARGE_READY_TEMPLATE_LANGUAGE: str = "en"
    # How often the outbound sweep runs (a single AsyncIOScheduler job that
    # scans for newly-eligible invoices / refills / ready orders).
    WHATSAPP_OUTBOUND_SWEEP_INTERVAL_MINUTES: int = 30
    # Backfill guards — only remind on entities that became eligible *recently*,
    # so enabling the feature never blasts every historical past-due invoice /
    # stale refill flag / old ready order on the first sweep. The per-entity
    # idempotency row (whatsapp_outbound_dispatches) then guarantees one send.
    WHATSAPP_BILLING_REMINDER_LOOKBACK_DAYS: int = 14
    WHATSAPP_REFILL_REMINDER_LOOKBACK_DAYS: int = 7
    WHATSAPP_PHARMACY_READY_LOOKBACK_HOURS: int = 24

    # ── Aria-on-WhatsApp (Phase 6 — compliance hardening) ────────────────
    # DPDP data-retention: a WhatsApp message log row holds the contact's
    # number and any free text the patient sent (potentially personal data).
    # The daily retention job hard-deletes rows older than this; the minimised
    # ``audit_logs`` trail (a redacted wa_id suffix + message type only, never
    # the body) is the durable compliance record that survives the purge.
    WHATSAPP_MESSAGE_RETENTION_DAYS: int = 90
    # How often the retention purge job runs.
    WHATSAPP_RETENTION_SWEEP_INTERVAL_HOURS: int = 24

    # ── Aria-on-WhatsApp (Phase 7 — analytics & conversation dashboard) ──
    # Offline-first, exactly like the Aria-Voice post-call pipeline: with
    # WHATSAPP_ANALYTICS_MODEL empty the deterministic rule-based analyser runs
    # alone (zero setup, zero cost). Set it to a local Ollama tag (e.g.
    # "qwen2.5:3b") to upgrade quality — on-device only, so patient message text
    # never leaves the machine. There is deliberately NO cloud tier here (owner
    # decision, 2026-08-15): sending patient message bodies to a third-party
    # processor is a DPDP consent question, not a config flag.
    WHATSAPP_ANALYTICS_ENABLED: bool = True
    WHATSAPP_ANALYTICS_MODEL: str = ""              # empty → rule-based only
    WHATSAPP_ANALYTICS_TIMEOUT_SECONDS: float = 20.0
    # How often the stitch/analyse sweeper runs. Slower than the voice
    # equivalent (20s) because WhatsApp has no live-call surface waiting on it;
    # the dashboard's own polling interval is the real freshness bound.
    WHATSAPP_ANALYTICS_INTERVAL_SECONDS: int = 120
    # Max messages stitched and max conversations analysed per sweeper pass —
    # bounds one tick's work so a large backlog drains over several passes
    # instead of blocking the scheduler.
    WHATSAPP_ANALYTICS_BATCH_SIZE: int = 200
    # How long per-turn LLM telemetry (intent, tokens, latency) captured on the
    # hot path waits in Redis for the stitcher to collect it. Only needs to
    # outlive the sweeper interval; kept well above it for restart tolerance.
    WHATSAPP_ANALYTICS_TURN_CTX_TTL_SECONDS: int = 3600
    # Conversation-level sentiment at or below this raises a front-desk
    # notification. −1.0 … +1.0 scale.
    WHATSAPP_ANALYTICS_NEGATIVE_ALERT_THRESHOLD: float = -0.5
    # Stamped on every conversation so a prompt/graph change's effect on
    # containment and sentiment stays measurable. Bump it whenever the Aria
    # prompts or graph shape change — it cannot be reconstructed later.
    WHATSAPP_ANALYTICS_PROMPT_VERSION: str = "aria-wa-v1"
    # Blended Claude Sonnet pricing in micro-rupees (₹1 = 1_000_000) per 1K
    # tokens, used to turn token counts into an indicative spend figure. These
    # are display-only estimates for the dashboard's cost panel — Meta's own
    # per-conversation billing is separate and authoritative for finance.
    WHATSAPP_ANALYTICS_COST_PER_1K_PROMPT_MICRO_INR: int = 250_000
    WHATSAPP_ANALYTICS_COST_PER_1K_COMPLETION_MICRO_INR: int = 1_250_000

    # ── Aria-on-WhatsApp (Phase 6 — background dispatcher) ───────────────
    # Notification-driven sends are enqueued (DB-only) and drained by a worker
    # so no Meta HTTP call sits on the triggering request's latency path.
    WHATSAPP_DISPATCH_INTERVAL_SECONDS: int = 30
    # Max rows a single worker tick drains (also bounds per-tick Meta volume).
    WHATSAPP_DISPATCH_BATCH_LIMIT: int = 50
    # Transient-failure retries before a queued send is marked ``dead``.
    WHATSAPP_DISPATCH_MAX_ATTEMPTS: int = 5
    # Exponential-backoff base: retry N waits base · 2^(N-1) seconds.
    WHATSAPP_DISPATCH_BACKOFF_BASE_SECONDS: int = 60

    @model_validator(mode="after")
    def _validate_secrets(self) -> Settings:
        """Reject weak JWT secrets at startup rather than at first sign-in."""
        if len(self.JWT_SECRET) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return self

    # ── Derived properties ────────────────────────────────────────────────

    @property
    def ai_mode(self) -> str:
        """``"live"`` when an Anthropic key is configured, otherwise ``"demo"``."""
        return "live" if self.ANTHROPIC_API_KEY else "demo"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse the comma-separated CORS string into a list of origins."""
        return [o.strip() for o in self.CORS_ORIGINS.split(",")]

    @property
    def is_development(self) -> bool:
        """True when ``APP_ENV == "development"`` — gates pretty logging etc."""
        return self.APP_ENV == "development"

    @property
    def redis_enabled(self) -> bool:
        """True when a non-empty :attr:`REDIS_URL` is set."""
        return bool(self.REDIS_URL)

    @property
    def whatsapp_configured(self) -> bool:
        """True once the Cloud API send-path has everything it needs.

        Webhook *receipt* only needs ``WHATSAPP_APP_SECRET`` (checked
        directly by the signature dependency); this gate is for *outbound*
        sends, which additionally need a token and a sender phone number id.
        """
        return bool(
            self.WHATSAPP_ACCESS_TOKEN and self.WHATSAPP_PHONE_NUMBER_ID
        )

    @property
    def analytics_real_data_providers_list(self) -> list[str]:
        """Providers allowed to run analytics inference against real data.

        The analytics fail-closed guard treats any provider NOT in this list
        as dev-only (synthetic data only). Parsed from the comma-separated
        ``ANALYTICS_REAL_DATA_PROVIDERS`` string.
        """
        raw = self.ANALYTICS_REAL_DATA_PROVIDERS.split(",")
        return [p.strip().lower() for p in raw if p.strip()]

    @property
    def analytics_model(self) -> str:
        """Active analytics model id, defaulting to :attr:`OPENAI_MODEL`."""
        return self.ANALYTICS_LLM_MODEL or self.OPENAI_MODEL


@lru_cache
def get_settings() -> Settings:
    """Return the cached :class:`Settings` instance.

    Cached for the lifetime of the process — re-reading env vars at runtime
    is a footgun (drift between workers, surprise behaviour after a deploy).
    Call this from FastAPI dependencies if you want explicit DI; most code
    just imports the module-level ``settings`` below.
    """
    return Settings()


# Module-level singleton — preferred import path for routers/services.
settings = get_settings()
