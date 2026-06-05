# Frontend Documentation Standards — Regency Healthcare

Applies to: `frontend/**/*.ts`, `frontend/**/*.tsx`

---

## Module header

Add to any file with meaningful reusable behaviour, route logic, state
management, API integration, or security relevance.

```ts
/**
 * <High-level purpose> for <feature/domain>.
 *
 * Key responsibilities:
 * - <responsibility>
 *
 * Notes:
 * - <assumption | security note | integration contract>
 *
 * @module
 */
```

Skip on barrel/index files unless they clarify non-obvious re-exports.

---

## React component

```tsx
/**
 * Renders the <purpose>.
 *
 * Responsibilities:
 * - <UI responsibility>
 * - <state / data responsibility>
 * - <accessibility | security | integration note>
 *
 * @remarks
 * Only used within the `(doctor)` route group — requires a valid doctor JWT.
 */
export function ComponentName({ prop }: ComponentNameProps) {}
```

### Props interface

```ts
/** Props for {@link ComponentName}. */
interface ComponentNameProps {
  /** MRN of the patient whose canvas is rendered. */
  patientId: string;

  /** Called when the doctor accepts AI-generated SOAP output. */
  onAccept: (soap: SOAPNote) => void;
}
```

Document props when they affect behaviour, carry security/role/locale
implications, or are part of a shared component API.

---

## Next.js App Router

### Page / layout

```tsx
/**
 * <Route group> dashboard page — `/doctor/queue`.
 *
 * Renders the OPD queue board. Access requires a valid `doctor` role JWT;
 * unauthenticated requests are redirected by `<DoctorGuard>` before render.
 *
 * Data: React Query `["doctor", "queue"]` — refetches on window focus.
 */
export default function QueuePage() {}
```

### Route handler

```ts
/**
 * POST /api/doctor/ai/soap-generate
 *
 * Streams AI-generated SOAP note tokens as Server-Sent Events.
 *
 * Request: `{ patientId: string, context: string }`
 * Response: SSE stream — `token` | `soap` | `done` | `error` events.
 *
 * Auth: Bearer JWT — `doctor` role required.
 * Safety: Output is assistive only; no data is persisted until the doctor
 *   explicitly accepts in `<AIOutputReview>`.
 */
export async function POST(request: Request) {}
```

---

## Zustand store (`lib/store.ts`)

```ts
/**
 * Global client-side state for Regency Healthcare.
 *
 * Slices:
 * - `auth`   — JWT, decoded role, patient_id. Persisted to localStorage.
 * - `locale` — active language ('en' | 'hi'). Persisted.
 * - `ui`     — transient UI flags (sidebar open, etc.). Not persisted.
 *
 * Security:
 * - JWT is stored in memory and localStorage only — never in a cookie.
 * - Clear `auth` slice on logout or 401 response to prevent stale sessions.
 * - Do not store sensitive patient data beyond the patient_id claim.
 */
export const useAppStore = create<AppState>()(persist(...))
```

Document: what is stored · why · when cleared · security caveats.
Never include real token examples.

---

## TanStack React Query

```ts
/**
 * Fetches the OPD queue for the authenticated doctor.
 *
 * Cache key: `["doctor", "queue"]`
 * Refetch: on window focus; `refetchInterval: 30_000` for notification bell.
 * Error: surfaces via `error` field — callers should render an error state.
 */
export function useDoctorQueue() {
  return useQuery({ queryKey: ["doctor", "queue"], queryFn: fetchQueue });
}
```

Mutation — document invalidation:

```ts
/**
 * Updates queue appointment status and invalidates `["doctor", "queue"]`
 * so the board reflects the new state without a manual refresh.
 */
export function useUpdateQueueStatus() {}
```

---

## SSE streaming (`lib/utils/sse.ts` and consumers)

```ts
/**
 * Consumes a POST-based Server-Sent Events stream from the backend AI endpoints.
 *
 * Stream lifecycle:
 * - Opens a fetch with `text/event-stream` Accept header.
 * - Calls `onEvent` for each `data:` line parsed from the stream.
 * - Emits `done` event on end-of-stream sentinel; cleans up the reader.
 *
 * Abort:
 * - Pass an `AbortSignal` to cancel mid-stream; partial state is discarded.
 *
 * HITL contract:
 * - No downstream mutation fires until the doctor accepts in `<AIOutputReview>`.
 * - Never auto-save streamed output.
 *
 * Event shapes: token | soap | discharge | interaction | done | error
 * (see backend/ARCHITECTURE.md §7.1 — AI streaming protocol)
 */
export async function streamSSE<T>(
  url: string,
  body: unknown,
  onEvent: (event: T) => void,
  signal?: AbortSignal,
): Promise<void> {}
```

---

## `lib/api.ts` — typed API client

```ts
/**
 * Typed API client for all Regency Healthcare backend domains.
 *
 * All request and response shapes are defined here as named TypeScript
 * interfaces. MSW handlers and component code import from this file so
 * that contract drift produces a TypeScript error immediately.
 *
 * Auth:
 * - Attaches `Authorization: Bearer <jwt>` from `useAppStore` when present.
 * - Callers handle 401 by clearing auth state and redirecting to login.
 *
 * Domains: auth · patient · doctor · queue · notes · prescriptions ·
 *          ipd · schedule · notifications · templates · ai
 */
```

For each domain function:

```ts
/**
 * Fetches the OPD queue.
 * @returns Array of {@link QueueAppointment} sorted by arrival order.
 * @throws {ApiError} On non-2xx responses.
 */
export async function getDoctorQueue(): Promise<QueueAppointment[]> {}
```

---

## i18n (`lib/i18n/`)

```ts
// lib/i18n/en.ts
/**
 * English UI string dictionary.
 *
 * Rules:
 * - Every user-facing string must have a matching key in hi.ts.
 * - A missing key surfaces as `undefined` in the UI — verify in QA.
 * - Keys use dot-notation domain prefix: "doctor.queue.statusLabel".
 */
```

When adding a new feature, add keys to **both** `en.ts` and `hi.ts` in the
same commit.

---

## MSW handlers (`mocks/handlers/`)

```ts
/**
 * MSW handler for `GET /api/doctor/queue`.
 *
 * Returns realistic seed data so the frontend works without a running backend.
 * Response shape must match `QueueAppointment[]` from `lib/api.ts`.
 *
 * Seed data includes patients from `_QUEUE` — add new entries there when
 * testing canvas flows for new patient IDs.
 */
```

Every new backend endpoint must have a matching MSW handler.

---

## Route guard components

```tsx
/**
 * Client-side route guard for the doctor portal.
 *
 * Renders children only when the Zustand store holds a JWT with `role === "doctor"`.
 * Unauthenticated visitors are redirected to `/staff-login?portal=doctor`.
 *
 * Security:
 * - This guard is UX-level only. Real authorization is enforced by the
 *   FastAPI `get_current_doctor` dependency on every protected endpoint.
 * - Never rely on this guard alone for access control decisions.
 */
export function DoctorGuard({ children }: { children: React.ReactNode }) {}
```

---

## shadcn/ui components

Regency Healthcare uses shadcn/ui as the base component library. When
documenting a component built on a shadcn primitive, name the primitive
and note any portal-specific constraints.

```tsx
/**
 * Pharmacy dispense confirmation dialog.
 *
 * Extends shadcn/ui `<Dialog>` with Regency validation UI for the FEFO
 * dispensing confirmation step.
 *
 * Responsibilities:
 * - Displays drug name, batch, expiry, and quantity before commit.
 * - Calls `onConfirm` after pharmacist confirms; triggers the dispense
 *   API call in the parent.
 * - Calls `onCancel` to dismiss without side effects.
 *
 * Security:
 * - This dialog is UX confirmation only. The underlying API call is gated
 *   by `get_current_pharmacist` on the backend — client confirmation does
 *   not bypass server-side role enforcement.
 *
 * Portal: `(admin)/pharmacy` — requires pharmacist role JWT.
 */
export function DispenseConfirmDialog({ prescriptionId, onConfirm, onCancel }: Props) {}
```

Rules:
- Never override shadcn styles with raw CSS — extend via `className` + Tailwind utilities.
- Document any shadcn primitive customisation so future editors understand
  the deviation before modifying it.
- If a shadcn component is specialised for a single portal, note the owning
  portal in the docstring.

---

## Portal guard pattern

Each route group has a role-gate component. Document every guard identically —
the UX-only caveat must appear every time so it is never forgotten.

```tsx
/**
 * Route guard for the `(admin)` portal group.
 *
 * Renders children only when the Zustand store holds a JWT with a role
 * in `ADMIN_ROLES` (`pharmacist | nurse | ops_admin | admin`).
 * Unauthenticated or wrong-role visitors are redirected to
 * `/staff-login?portal=admin`.
 *
 * Security:
 * - UX-level only. Every protected endpoint enforces role on the backend
 *   via `get_current_admin` / `get_current_pharmacist` dependencies.
 * - Never rely on this guard alone for access-control decisions.
 *
 * Portals covered: operations · pharmacy · nursing · grievance · staff hub
 */
export function AdminGuard({ children }: { children: React.ReactNode }) {}
```

Guard inventory — document each with the pattern above:

| Guard | Route group | Allowed roles | Redirect |
|---|---|---|---|
| `DoctorGuard` | `(doctor)` | `doctor` | `/staff-login?portal=doctor` |
| `AdminGuard` | `(admin)` | `pharmacist \| nurse \| ops_admin \| admin` | `/staff-login?portal=admin` |
| `PatientGuard` | `(portal)` | `patient` (+ caregiver acting-for) | `/login` |

When adding a guard for a new portal, add a row to this table in
`frontend/ARCHITECTURE.md` as well.

---

## Caregiver context (`X-Acting-For`)

When a caregiver activates an "acting for" session, the frontend attaches
`X-Acting-For: <patient_id>` to every API call for that session. Document
every hook or API function that participates in the caregiver flow.

```ts
/**
 * Fetches the active medication list for the effective patient.
 *
 * Cache key: `["patient", "medications", effectivePatientId]`
 * `effectivePatientId` resolves to `auth.actingFor` when a caregiver
 * session is active, otherwise to `auth.patientId`.
 *
 * Auth:
 * - Attaches `X-Acting-For: <actingFor>` header when `actingFor` is set
 *   in the Zustand auth slice.
 * - The backend validates the caregiver relationship before returning data;
 *   this hook does not perform that check client-side.
 *
 * Security:
 * - Cache keys are intentionally scoped to `effectivePatientId` — caching
 *   under `auth.patientId` alone would leak the target patient's data into
 *   the caregiver's own cache and vice versa.
 */
export function usePatientMedications() {}
```

---

## Cache key conventions (caregiver-aware)

Patient-portal React Query cache keys **must** include the effective patient
ID — not the logged-in caregiver's own `patientId` — to prevent cross-patient
data leakage.

```ts
// Pattern: ["domain", "resource", effectivePatientId]
// effectivePatientId = auth.actingFor ?? auth.patientId

const effectivePatientId = useEffectivePatientId(); // always use this hook

const { data } = useQuery({
  queryKey: ["patient", "medications", effectivePatientId],
  queryFn: () => fetchMedications(effectivePatientId),
});
```

Document `useEffectivePatientId` (or its equivalent in the codebase) so its
contract is always visible:

```ts
/**
 * Resolves the effective patient ID for data fetching in the patient portal.
 *
 * Returns `auth.actingFor` when a caregiver session is active;
 * otherwise returns `auth.patientId` for a self-service patient.
 *
 * Why: React Query must cache caregiver-context responses separately from
 * the caregiver's own data to prevent cross-patient data bleed.
 * Invalidate the relevant queries on caregiver session start and end.
 */
export function useEffectivePatientId(): string {}
```

Rules:
- Never use `auth.patientId` alone as a cache key in patient-portal hooks.
- Invalidate `["patient", "*", effectivePatientId]` queries on caregiver
  session start and end so stale data clears immediately.
- If a hook does **not** support caregiver context (e.g., profile settings
  for the logged-in user), document that explicitly so callers know.
