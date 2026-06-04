# Frontend Standards — Next.js App

Detailed conventions for `frontend/`. Deep system map:
[`frontend/ARCHITECTURE.md`](../../../../frontend/ARCHITECTURE.md). Quick
anti-patterns: the scoped `frontend/app/(<group>)/CLAUDE.md`.

---

## 1. Route groups & guards

Route groups are **layout boundaries, not URL segments**. `(doctor)` adds
nothing to the URL — `/doctor/dashboard` lives at
`app/(doctor)/doctor/dashboard/page.tsx`.

| Group | URL | Auth |
|---|---|---|
| `(public)` | `/`, `/home`, `/doctors`, `/hospitals`, `/specialties`, `/appointments`, `/grievance`, `/staff-login` | none |
| `(portal)` | `/portal/*` | Patient JWT (`useRequireAuth()` / `PatientShell`) |
| `(doctor)` | `/doctor/*` | Doctor JWT (`DoctorShell` / `<DoctorGuard>`) |
| `(admin)` | `/operations`, `/pharmacy`, `/nurse`, `/admin/*`, `/billing/*`, `/staff-portal` | `<AdminGuard allow={[...]}>` per page |
| `(frontdesk)` | `/frontdesk/*` | `FrontDeskGuard` from the group layout (roles `front_desk`, `admin`) |
| `(lab)` | `/lab/*` + public `/lab-display` | `<AdminGuard allow={["admin"]} portal="lab">` |

- **`(public)`:** never import auth hooks or read patient JWT; default to
  Server Components, add `'use client'` only for interactivity; SEO-friendly
  semantic HTML; cards consume transformer functions (`toDoctorCard`,
  `toHospitalSummary`, `toSpecialty`) so `name_en` shapes never reach JSX.
- **`(portal)`:** every page sits under `PatientShell` or calls
  `useRequireAuth()`. No bespoke `<header>`/`<nav>` — the shell owns chrome.
- **`(doctor)`:** AI streaming output **always** wraps in `<AIOutputReview>`
  (HITL). Signed SOAP notes are immutable — amendments via `NoteAmendModal`.
- **`(admin)`/`(lab)`:** every page wraps `<AdminGuard allow={[...]}>`;
  `PortalLogoBar` is the only chrome — never add a duplicate header / sign-out.

---

## 2. State management

| State | Tool |
|---|---|
| Server state (`/api/*`) | TanStack React Query |
| Auth + locale + caregiver context (persists) | Zustand `persist` (narrow `partialize` whitelist) |
| Caregiver "acting-for" (volatile per tab) | Zustand, **NOT** persisted |
| Pure UI (modal open, hover) | `useState` |

- `activeDependentId` / `activeDependentName` are intentionally not
  persisted; `clearAuth()` wipes them so a new login can't inherit a prior
  user's acting-for context.

### Caregiver-aware cache keys (the load-bearing rule)
Every `useQuery` whose data depends on patient context **must** end its key
with `acting ?? "self"`:
```tsx
const acting = useAppStore((s) => s.activeDependentId);
useQuery({ queryKey: ["portal", "vitals", acting ?? "self"], queryFn: portalApi.vitals });
```
Context-in-the-key gives each profile its own cache slot — invalidation
alone leaks the previous dependent's data while the refetch is in flight.
For patient-id-in-URL pages (billing/labs/Rx) compose `acting ?? selfPatientId`.

---

## 3. API client (`lib/api.ts`)

- Single file, single source of truth for every request/response interface
  and every `xxxApi` block. API types are **not** split into per-component
  files — MSW handlers + UI share these interfaces so contract drift is a
  TS error.
- `request<T>()` / `requestWithMeta<T>()` auto-attach `Authorization`,
  `X-Acting-For` (**omitted for `/caregiver/*` paths**), and JSON content
  type; handle 401 → single-flight refresh → retry once → hard sign-out on
  failure; 204 → `undefined`; non-2xx → `ApiError`.
- Add a transformer whenever the backend returns `name_en`/`name_hi`.

### SSE
- AI streaming (doctor `AICopilot`, Aria `/chat-stream`): POST-based
  `streamSSE<T>(url, body, onEvent, signal)` from `lib/utils/sse.ts` —
  always pass an `AbortController.signal`.
- Live OPD tracker (`/portal/appointments/[id]`): native `EventSource`
  against `GET /api/sessions/{id}/stream` (no-auth, non-PII).

---

## 4. i18n

- `lib/i18n/en.ts` is the source of truth (type inference uses it);
  `hi.ts` must mirror **every** key — both files must compile
  (`npm run typecheck`).
- Strings come through `useI18n()` → `t.<namespace>.*`. Namespace per
  portal: `t.portal.*`, `t.doctor.*`, `t.frontDesk.*`, `t.lab.*`,
  `t.pharmacyMvp.*`, etc.

---

## 5. Components & conventions

- One file per concept; compound components keep subcomponents in-folder.
  Prop types live with the component (no per-component `types.ts`).
- Reuse shared primitives — `PortalPageHero`, `PortalEmptyState`,
  `useToast()` (variants `default`/`destructive`/`success`/`warning`),
  shadcn `<Badge>` for status (no inline colour hex). Tailwind only,
  no inline layout styles. Print via `print:hidden` + `@media print`.
- **Money:** backend sends integer paise — render with `formatRupees`/
  `formatINR` (`paise/100`), never `Number(x).toFixed(2)` on raw paise.

---

## 6. MSW (`mocks/handlers/`)

- Per-domain handler files mirror the API contract; register in
  `handlers/index.ts`. Toggle with `NEXT_PUBLIC_USE_MSW=true` (`dev:mock`).
- Use to build UI before the backend exists (e.g. the nurse portal today),
  and for deterministic manual QA.

---

## 7. TypeScript & quality bar

- `strict: true`; implicit-any is an error. Let `useQuery({ queryFn })`
  infer data types — annotate only when TS gets confused.
- TanStack Query v5: no `onSuccess`/`onError` on `useQuery` — use
  `useEffect` on data or move side-effects into `useMutation`.
- Quality gate today: `npm run typecheck` + `npm run lint` + manual smoke
  (Jest is wired but has no suites yet).

---

## 8. Documentation routing (when explicitly requested)

| You added… | Document in |
|---|---|
| New page | that group's `CLAUDE.md` page table + `frontend/ARCHITECTURE.md` (§8 doctor / §9 patient / §10 public / §11 admin) |
| Shared component | `frontend/ARCHITECTURE.md §6` |
| New `xxxApi` block | `frontend/ARCHITECTURE.md §4` |
| New i18n namespace | both `en.ts` + `hi.ts` (mandatory) |
| New Zustand slice | `frontend/ARCHITECTURE.md §3` |
| New portal | `docs/portals.md` + `docs/features_delivered.md` + a `docs/domains/<domain>.md` entry |
