# Production Code Quality Standards — Regency Healthcare

Apply these rules to every file you write or edit. These are not optional
style preferences — they are production-grade requirements for a healthcare
system handling patient data.

---

## 1. Naming

| Context | Rule | Example |
|---------|------|---------|
| Python functions / variables | `snake_case` | `get_current_doctor` |
| Python classes / Pydantic models | `PascalCase` | `QueueStatusUpdate` |
| TypeScript functions / variables | `camelCase` | `fetchDoctorQueue` |
| TypeScript React components | `PascalCase` | `QueuePatientCard` |
| TypeScript interfaces / types | `PascalCase` | `QueueAppointment` |
| React Query cache keys | tuple strings, domain-first | `["doctor", "queue"]` |
| Event names (structlog) | `snake_case`, verb_noun | `"queue_status_updated"` |
| CSS / Tailwind class ordering | layout → spacing → colour → state | per Tailwind docs |

Names must be self-explanatory. If a reviewer needs to open the implementation
to understand what a function does from its name, the name is wrong.

---

## 2. Function design

- **Single responsibility.** One function does one thing. If you need "and" to
  describe it, split it.
- **Max ~40 lines per function** (Python or TypeScript). Beyond that, extract
  named helpers. Exceptions: complex switch/match blocks with uniform cases.
- **No boolean flag parameters.** `sendEmail(user, true)` — what does `true`
  mean? Use named options or separate functions.
- **Explicit return types** on all public TypeScript functions and all FastAPI
  route handlers.
- **Early returns** over nested if-else chains.

```python
# Good
async def get_appointment(db, appointment_id, actor):
    appointment = await db.get(QueueAppointment, appointment_id)
    if not appointment:
        raise NotFoundError(f"Appointment {appointment_id} not found")
    if appointment.doctor_id != actor.id:
        raise ForbiddenError("Appointment belongs to a different doctor")
    return appointment

# Bad — deep nesting hides the main path
async def get_appointment(db, appointment_id, actor):
    appointment = await db.get(QueueAppointment, appointment_id)
    if appointment:
        if appointment.doctor_id == actor.id:
            return appointment
        else:
            raise ForbiddenError(...)
    else:
        raise NotFoundError(...)
```

---

## 3. Error handling

### Python (FastAPI services)

- Define domain errors in `app/exceptions.py`: `NotFoundError`,
  `ForbiddenError`, `DomainError`, `AuthenticationError`.
- Services raise domain errors. Routers catch them and map to HTTP status.
- Never swallow exceptions silently — log at `ERROR` level with `exc_info=True`.

```python
# Router pattern
try:
    result = await queue_service.update_status(db, appointment_id, body.status, user)
except NotFoundError as exc:
    raise HTTPException(status_code=404, detail=str(exc)) from exc
except DomainError as exc:
    raise HTTPException(status_code=422, detail=str(exc)) from exc
```

### TypeScript (React)

- React Query surfaces errors via `error` field — always render an error state.
- SSE consumers must handle the `error` event type from the stream.
- Never use empty catch blocks. Log to `console.error` at minimum; surface to
  the user via the toast system (`useToast`) for actionable errors.

```ts
// Good
const { data, error, isLoading } = useDoctorQueue();
if (error) return <ErrorState message={error.message} />;

// Bad
try {
  await updateStatus(id, status);
} catch {} // silent swallow — never do this
```

---

## 4. Async / concurrency

### Python

- All database operations must use `async`/`await` — no sync SQLAlchemy calls
  in an async route.
- Never use `asyncio.run()` inside a FastAPI handler.
- Background jobs (APScheduler) run in a thread pool by default — do not block
  the event loop inside a job.

### TypeScript

- All API calls in React components go through React Query — no raw `fetch`
  in component bodies.
- Streaming AI calls use `streamSSE` from `lib/utils/sse.ts` — never roll a
  custom SSE consumer.
- Always pass `AbortSignal` to streaming calls so they cancel on component
  unmount.

---

## 5. Security — non-negotiable

- **JWT**: never log the raw token. Log only `sub` and `role`.
- **OTPs**: never log the OTP value. Log only `phone` and `event` type.
- **Passwords**: use bcrypt via the configured context. Never store or log
  plaintext.
- **Patient data**: minimise what is included in log lines and AI prompts.
  Use `patient_id` (UUID) as the identifier — never name + DOB + MRN in the
  same log line.
- **HITL contract**: all AI-generated output is gated by `<AIOutputReview>`.
  No AI content is persisted until the doctor explicitly accepts. Enforce this
  in every new AI feature — there are no exceptions.
- **Role gates**: every new FastAPI route that is not public must use one of
  `get_current_user`, `get_current_doctor`, or `get_current_admin` as a
  dependency. Client-side guards are UX only.
- **Portable ORM types**: never import from `sqlalchemy.dialects.postgresql`.
  Use `sa.Uuid`, `sa.JSON`, `sa.String` so SQLite works in tests.

---

## 6. Database / ORM

- All queries are async (`await session.execute(...)`).
- Use `select()` with explicit column lists for read-heavy queries —
  avoid `SELECT *` on large tables.
- Wrap multi-step mutations in a single `async with session.begin()` block.
- Do not call `session.commit()` inside service functions — let the router
  or the session middleware manage the transaction boundary.
- Always commit the migration file and the model edit in the same PR.
  Include `render_as_batch=True` context (already set in `alembic/env.py`).

---

## 7. React component patterns

- **No inline logic in JSX.** Extract computed values to named variables above
  the return statement.
- **No anonymous arrow functions as event handlers in JSX** for non-trivial
  logic — extract to named handlers.
- **Co-locate state** at the lowest common ancestor. Avoid lifting state to
  the Zustand store unless it truly survives page navigation or is needed
  across distant components.
- **Skeleton / loading states** are required for every data-fetching component.
  Use `isLoading` from React Query.
- **Key prop**: always use stable IDs (appointment.id, patient.mrn) as React
  `key` — never array index on data that can reorder.

```tsx
// Good
function QueueBoard({ appointments }: { appointments: QueueAppointment[] }) {
  const sorted = useMemo(
    () => [...appointments].sort((a, b) => a.position - b.position),
    [appointments],
  );

  function handleStatusChange(id: number, status: QueueStatus) {
    updateStatus.mutate({ id, status });
  }

  return (
    <ul>
      {sorted.map((appt) => (
        <QueuePatientCard
          key={appt.id}
          appointment={appt}
          onStatusChange={handleStatusChange}
        />
      ))}
    </ul>
  );
}
```

---

## 8. File size limits

| File type | Soft limit | Action when exceeded |
|-----------|-----------|----------------------|
| React component (`.tsx`) | 250 lines | Extract sub-components |
| Python service module | 300 lines | Split by domain sub-feature |
| Python router module | 150 lines | Extract to separate router file |
| `lib/api.ts` | 600 lines | Split into domain-specific API modules |
| `mocks/handlers/*.ts` | 400 lines | Split by domain |

These are guidance thresholds, not hard build failures. Apply judgement.

---

## 9. Testing expectations

New features must ship with:

| Layer | Minimum |
|-------|---------|
| FastAPI service | Unit tests covering happy path + at least one error case |
| Critical flows (auth, HITL accept/reject, discharge) | E2E test |
| MSW handler | Must be present before frontend component is merged |
| i18n keys | Both `en.ts` and `hi.ts` updated in the same commit |

Run before marking PR ready:

```bash
# Backend
cd backend && pytest -q

# Frontend
cd frontend && npx tsc --noEmit && npm run lint
```

---

## 10. PR hygiene

- PR title: `feat(scope): description` / `fix(scope): description` /
  `docs(scope): description` / `refactor(scope): description`.
- Every PR that adds a feature must include the scoped architecture docs
  checklist from `references/architecture-update.md`.
- Do not merge with `TODO` comments unless they reference a tracked issue
  (`TODO(#123): reason`).
- Do not merge with commented-out code blocks.
- Squash-merge feature branches; preserve merge commits for releases.
