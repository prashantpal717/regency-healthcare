# Backend Documentation Standards — Regency Healthcare

Applies to: `backend/**/*.py`

---

## Module-level docstring

Every non-trivial module gets a top-of-file docstring.

```python
"""Authentication service for Regency Healthcare staff and patient flows.

This module owns all JWT issuance, OTP lifecycle management, and credential
verification. It is vendor-agnostic — no HTTP framework imports.

Key conventions:
- OTPs expire in `settings.OTP_TTL_SECONDS`; replay protection via Redis SET NX.
- JWTs are HS256, signed with `settings.JWT_SECRET`.
- Plaintext passwords and OTPs are never logged.
"""
```

---

## FastAPI router (thin wrapper rule)

Routers do three things: validate input via Pydantic, call a service function,
map domain errors to HTTP status codes. Business logic belongs in `services/`.

```python
@router.patch("/queue/{appointment_id}/status", response_model=QueueStatusResponse)
async def update_queue_status(
    appointment_id: int,
    body: QueueStatusUpdate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_doctor),
) -> QueueStatusResponse:
    """Update the status of an OPD queue appointment.

    Transitions allowed: WAITING → ARRIVED → IN_CONSULT → DONE | NO_SHOW.
    Invalid transitions raise ``DomainError`` which maps to HTTP 422.

    Auth:
        Requires a valid doctor JWT. The doctor can only update appointments
        in their own queue (enforced in ``queue_service``).

    Returns:
        Updated appointment status.

    Raises:
        HTTP 404: Appointment not found.
        HTTP 422: Invalid status transition.
    """
    return await queue_service.update_status(db, appointment_id, body.status, user)
```

---

## Service layer

```python
async def update_status(
    db: AsyncSession,
    appointment_id: int,
    new_status: QueueStatus,
    actor: CurrentUser,
) -> QueueAppointment:
    """Transition an OPD appointment to a new status.

    Args:
        db: Async database session.
        appointment_id: Primary key of the appointment to update.
        new_status: Target ``QueueStatus`` value.
        actor: Authenticated doctor performing the transition.

    Returns:
        The updated ``QueueAppointment`` ORM object.

    Raises:
        NotFoundError: If the appointment does not exist or belongs to a
            different doctor.
        DomainError: If the status transition is not permitted by the
            workflow rules.

    Note:
        The transition table is defined in ``QueueStatus.allowed_transitions``.
        No audit log entry is written here — ``AuditMiddleware`` handles that
        for all mutating routes automatically.
    """
```

---

## SQLAlchemy ORM models (`app/models/`)

```python
class QueueAppointment(Base, TimestampMixin):
    """OPD queue appointment linking a patient to a scheduled slot.

    Lifecycle:
        WAITING → ARRIVED → IN_CONSULT → DONE | NO_SHOW

    Portable types:
        All columns use ``sa.Uuid``, ``sa.JSON``, ``sa.String`` — never
        ``sqlalchemy.dialects.postgresql.*`` — so SQLite works in tests.

    Audit:
        Row mutations are captured by ``AuditMiddleware``; no explicit
        audit calls needed in service code for standard CRUD.
    """

    __tablename__ = "queue_appointments"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    # FKs reference `patients.id`; eager-load via relationship when rendering canvas.
    status: Mapped[str] = mapped_column(sa.String(20), default="WAITING")
```

Column-level comments: add only for non-obvious constraints, default values
with business meaning, or denormalised fields.

---

## Pydantic schemas (`app/schemas/`)

```python
class QueueStatusUpdate(BaseModel):
    """Request body for `PATCH /api/doctor/queue/{id}/status`.

    Validation:
        `status` must be a valid ``QueueStatus`` enum value.
        The transition legality is checked in the service layer, not here.
    """

    status: QueueStatus

    model_config = ConfigDict(str_strip_whitespace=True)
```

---

## FastAPI dependencies (`app/dependencies.py`)

```python
async def get_current_doctor(
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    """Dependency gate — allows only authenticated doctors.

    Raises:
        HTTP 403: If the token role is not ``doctor``.

    Usage:
        ``user: CurrentUser = Depends(get_current_doctor)``

    Security:
        This is the authoritative server-side gate for all doctor portal
        endpoints. Client-side ``<DoctorGuard>`` is UX-only.
    """
```

---

## AI client integration (`app/ai/`)

```python
async def stream_soap_generate(request: SOAPRequest) -> AsyncIterator[str]:
    """Stream AI-generated SOAP note tokens for the doctor portal.

    Args:
        request: Clinical context — patient summary, chief complaint, vitals.

    Yields:
        Serialised SSE chunks. Event shapes: ``token`` | ``soap`` | ``done``
        | ``error``. See backend/ARCHITECTURE.md §7.1 for the full event schema.

    Safety:
        Generated output is assistive only. No clinical data is persisted
        until the doctor explicitly accepts in the ``AIOutputReview`` HITL gate.

    Fallback:
        If ``ANTHROPIC_API_KEY`` is unset, ``DemoClient`` returns deterministic
        canned responses that match the same SSE event shapes.
    """
```

Document every AI endpoint:
- Input clinical context fields
- Output SSE event shapes
- HITL contract (never auto-saved)
- Demo/fallback behaviour
- Safety / data minimisation notes

---

## Alembic migrations

```python
"""Add queue_appointments table.

Revision: <id>
Previous: <down_revision>

Changes:
    - Adds ``queue_appointments`` table with status lifecycle columns.
    - All types use portable SQLAlchemy generics (no dialect-specific imports)
      to preserve SQLite compatibility in tests.

Rollback:
    ``downgrade()`` drops the table. Data is not preserved on downgrade.
"""
```

Always commit the migration and the model edit in the same PR.

---

## Redis client (`app/redis_client.py`)

```python
"""Redis client factory with in-memory fallback for development.

Usage:
    ``redis = get_redis_client()`` — returns real Redis or ``_MemoryRedis``.

Production:
    Set ``REDIS_URL`` to a real Redis instance. In-memory fallback is
    single-worker only and does not survive restarts.

Keys used:
    - ``otp:{phone}``        — OTP value + expiry (TTL set on write).
    - ``session:{token_jti}``— Revoked JWT tracking (optional).
"""
```

---

## APScheduler jobs (`app/tasks/`)

```python
"""Metrics jitter background job.

Schedule:
    Runs every ``settings.METRICS_JITTER_INTERVAL`` seconds via APScheduler.

Purpose:
    Simulates realistic metric drift in demo environments to make dashboards
    look live during presentations.

Idempotency:
    Each run overwrites the existing synthetic metric rows — safe to re-run.

Side effects:
    Writes to ``synthetic_metrics`` table only. No external calls.

Failure behaviour:
    APScheduler logs exceptions and reschedules; the app continues running.
"""
```

---

## structlog logging rules

```python
# Log stable operation identifiers only. Never log: JWTs, OTPs, plaintext
# passwords, raw LLM prompts, full patient records, or API keys.
log.info("queue_status_updated", appointment_id=appointment_id, new_status=new_status)
```

Use structured key=value pairs. In prod, JSON output is consumed by log
shippers — keep keys consistent across calls.

Pass `X-Request-ID` through log context so distributed traces are linkable.

---

## Middleware (`app/middleware/`)

```python
"""Audit log middleware.

Appends a row to ``audit_logs`` for every mutating HTTP method (POST, PATCH,
PUT, DELETE). New mutating routes are covered automatically.

If a route must be excluded from auditing, add it to ``AUDIT_EXCLUDE_PATHS``
in ``config.py`` with a comment explaining why.

Schema: actor_id · actor_role · method · path · status_code · request_id · ts
"""
```

---

## OpenAI / LangChain / LangGraph integration (`app/ai/`)

The Aria chatbot and patient health-insights pipeline use OpenAI `gpt-5-nano-mini`
via LangChain + LangGraph with BM25 (vectorless) RAG. These are **not** HITL
flows — document them differently from the Anthropic HITL doctor endpoints.

```python
async def run_aria_turn(session_id: str, user_message: str) -> AriaResponse:
    """Execute one turn of the Aria chatbot via LangGraph agent loop.

    Aria uses a ``StateGraph`` with BM25 retrieval over the hospital
    knowledge corpus to ground responses in Regency content.

    Args:
        session_id: Identifies the conversation for LangGraph checkpoint
            continuity across turns. Stored in Redis; does not persist PII.
        user_message: Raw patient or visitor input, stripped of PII before
            being passed to the graph.

    Returns:
        ``AriaResponse`` with ``message``, ``intent``, and optional
        ``booking_payload`` when the booking intent is complete.

    Model:
        ``gpt-5-nano-mini`` via ``ChatOpenAI``. When ``OPENAI_API_KEY`` is unset,
        ``DemoClient`` returns deterministic canned Aria responses that match
        the same response shape.

    RAG:
        BM25 retriever over ``backend/app/ai/knowledge/`` — department info,
        doctor profiles, FAQs, and consent policies. No embeddings required.

    Safety:
        No patient PII is stored in LangGraph checkpoint state beyond
        ``session_id``. Booking payloads require explicit user confirmation
        before any appointment record is written to the database.
    """
```

Document every LangGraph / LangChain integration with:
- **Graph or chain name** and module path
- **Model** used + fallback/demo behaviour when API key is absent
- **RAG source** — corpus path, retriever type (BM25, vector, hybrid)
- **State checkpoint contract** — what is persisted, what is discarded,
  where the checkpoint is stored (Redis / in-memory)
- **Safety / PII notes** — what patient data, if any, enters the graph

---

## Caregiver middleware (`X-Acting-For`)

```python
async def get_acting_for_patient(
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_user),
) -> uuid.UUID | None:
    """Resolve the effective patient from caregiver context.

    Reads the ``X-Acting-For`` request header. When present, validates that
    the authenticated user has an active, non-expired caregiver relationship
    with the requested patient in ``caregiver_relationships``.

    Args:
        request: Incoming HTTP request (header source).
        db: Async database session for relationship lookup.
        user: Authenticated user (the potential caregiver).

    Returns:
        Target patient UUID when a valid caregiver relationship exists;
        ``None`` when the header is absent (self-service patient flow).

    Raises:
        HTTP 403: Header present but relationship not found, expired, or revoked.

    Security:
        The header value is never trusted without a database check. A patient
        cannot spoof caregiver access to an unrelated patient's data by
        fabricating the ``X-Acting-For`` header — the relationship row must
        exist and be active.

    Logging:
        Log only ``actor_id`` and ``target_patient_id`` (UUIDs). Never log
        patient name, DOB, or MRN in the same log line.
    """
```

Every endpoint that supports caregiver context must:
1. Include `acting_for: uuid.UUID | None = Depends(get_acting_for_patient)`.
2. Document in its docstring whether it **respects** or **ignores** `acting_for`,
   and why — don't leave callers guessing.
3. Scope all data queries to `acting_for` when set, `user.patient_id` otherwise.

---

## Consent middleware (DPDP Act 2023 / IT Act 2000)

```python
"""Consent enforcement middleware — DPDP Act 2023 compliance.

Intercepts mutating requests on patient-data routes and verifies that a
valid consent record exists for the data category being accessed.

Consent record schema:
    patient_id · data_category · policy_version · captured_at (UTC timestamp)
    All four fields are required. Partial or version-mismatched records fail.

Exempt routes:
    Emergency pathways listed in ``CONSENT_EXEMPT_PATHS`` in ``config.py``.
    Every exemption requires a comment with the legal basis (e.g., emergency
    care carve-out under DPDP Act §7(d)).

Audit:
    Every consent check — pass or fail — is written to ``audit_logs`` by
    ``AuditMiddleware``. Do not duplicate audit writes in service code.

Failure mode:
    Missing or expired consent → HTTP 451 (Unavailable For Legal Reasons).
    The patient portal surfaces this as a consent re-prompt screen.

Mutations on patient data:
    Write to ``audit_logs`` via ``AuditMiddleware`` automatically for all
    POST / PATCH / PUT / DELETE routes. No explicit service-layer audit
    calls are needed for standard CRUD.
"""
```

When documenting any route that touches patient data, state in its docstring:
- Which **data category** it accesses (e.g., clinical records, billing, contact).
- Whether it is **consent-gated** or **exempt** (and the legal basis if exempt).
- Whether audit logging is automatic (via middleware) or requires an explicit call.
