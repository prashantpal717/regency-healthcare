# Frontend — Claude Code Context

Loaded automatically when working in `frontend/**`. Inherits the
[root `CLAUDE.md`](../CLAUDE.md).

Deep reference: [`frontend/ARCHITECTURE.md`](./ARCHITECTURE.md).

---

## Stack

- Next.js **14.2.4** (App Router — NOT Next 15; `params` is a plain object, not a Promise)
- React 18.3.1 + TypeScript 5+
- Tailwind CSS 3.4 + `tailwindcss-animate` + shadcn/ui via Radix primitives
- TanStack React Query 5.40
- Zustand 4.5 (with `persist` middleware)
- Lucide React for icons
- MSW 2.3 for mockable handlers
- next/font + class-variance-authority + clsx + tailwind-merge

---

## Layout (top-level reminder)

```
frontend/
├── app/
│   ├── (public)/   Marketing site — Navbar + Footer + Aria widget
│   ├── (portal)/   Patient portal — needs patient JWT
│   ├── (admin)/    Operations / Pharmacy / Nurse / Grievance / Staff hub
│   └── (doctor)/   Doctor portal — self-contained chrome
├── components/
│   ├── layout/     Navbar, Footer, AdminGuard, PortalHeader
│   ├── doctor/     Doctor portal feature components
│   ├── patient/    Patient portal chrome (shell/, PortalEmptyState, PortalPageHero)
│   ├── caregiver/  ProfileSwitcher
│   ├── aria/       Aria chatbot widget
│   ├── doctors/    Public doctor cards
│   └── ui/         Headless primitives
├── lib/
│   ├── api.ts      Typed API client + every domain type (auto-attaches X-Acting-For)
│   ├── store.ts    Zustand store (auth + locale + caregiver context)
│   ├── i18n/       en.ts + hi.ts dictionaries; useI18n() hook
│   ├── hooks/      useRequireAuth, useToast, useI18n
│   └── utils/      sse.ts (POST-based SSE consumer), format.ts, cn.ts
└── mocks/          MSW handlers (per-domain)
```

Scoped rules live in:
- `app/(public)/CLAUDE.md`
- `app/(portal)/CLAUDE.md`
- `app/(doctor)/CLAUDE.md`
- `app/(admin)/CLAUDE.md`

---

## Hard rules (frontend-specific)

1. **Next.js 14, not 15.** `params` is `{ id: string }`, not `Promise<{ id: string }>`. Don't `use(params)`.
2. **Server state goes through React Query.** Never `useState` for data from `/api/*`. Cache keys are `["domain", "subdomain", ...modifiers]`.
3. **Caregiver-aware cache keys.** Any portal page that hits `/api/patients/me/*` MUST suffix its query key with the active context: `queryKey: ["portal", "vitals", acting ?? "self"]`. See `frontend/app/(portal)/CLAUDE.md`.
4. **Use the API client.** All HTTP goes through `request()` / `requestWithMeta()` in `lib/api.ts`. They auto-attach `Authorization` + `X-Acting-For` + handle 401 refresh.
5. **i18n parity.** Every user-facing string ships in BOTH `lib/i18n/en.ts` and `lib/i18n/hi.ts`. Use `t.portal.vitals` style accessors, not raw strings.
6. **AI output gets a HITL gate.** Streaming AI components wrap output in `<AIOutputReview>` (doctor portal) or an equivalent accept/reject UI. Never auto-save.
7. **AdminGuard wraps every admin page.** `<AdminGuard allow={["admin"]}>` etc. — see `app/(admin)/CLAUDE.md`.
8. **Mobile-first.** Tailwind default = mobile; `sm:` / `md:` / `lg:` for upscaling. Test at 375 px before shipping.

---

## Stack-version pitfalls (the ones we've hit)

- **`<Link>` in Next 14:** prefetch behaviour differs dev vs prod. Use explicit `router.prefetch()` in an effect for guaranteed fast nav (see `PatientShell.tsx`).
- **MSW + SSE:** MSW doesn't stream Server-Sent Events well. SSE flows go to the real backend or are mocked at the component level.
- **Zustand `persist`:** only fields in `partialize` survive a refresh. Volatile UI state (modal open, hover) stays out of the store.
- **TanStack Query 5:** `useQuery` callback signature changed from v4 — `onSuccess` / `onError` removed from `useQuery` (still in `useMutation`).

---

## Workflow

| Task | Command |
|---|---|
| Add a portal page          | `/add-portal-page <portal> <name>` |
| Bootstrap a new portal     | `/new-portal <name>` |
| Audit a portal's conventions | `/audit-portal <portal>` |
| Type-check                 | `cd frontend && npm run typecheck` (= `tsc --noEmit`) |
| Lint                       | `cd frontend && npm run lint` |
| Dev (real backend)         | `cd frontend && npm run dev` |
| Dev (MSW mocked)           | `cd frontend && npm run dev:mock` |
| Build                      | `cd frontend && npm run build` |

`.env.local` must contain `API_URL=http://localhost:8000` for the
real-backend dev mode.

---

## Anti-patterns

- ❌ Direct `fetch('/api/...')` — use `get` / `post` / `patch` from `lib/api.ts`.
- ❌ Hard-coded strings in JSX — add to `lib/i18n/en.ts` + `hi.ts` first.
- ❌ `useState` for server data — that's what React Query is for.
- ❌ `'use client'` on every file — only add it where you actually need client features.
- ❌ Importing from `mocks/handlers/*` outside `lib/api.ts` + components — handlers are an MSW concern, not application logic.
- ❌ Inline `<style>` or `style={{}}` for layout — use Tailwind classes.
- ❌ Reading `localStorage` directly — go through Zustand (which already handles `persist`).
- ❌ Caching server data with the same key across caregiver contexts — bug bait. Always suffix `acting ?? "self"`.

---

## When to update which doc

| You added… | Update |
|---|---|
| A new page in a route group | The page list in that group's `CLAUDE.md` |
| A new shared component | `frontend/ARCHITECTURE.md` component map |
| A new `xxxApi` block in `lib/api.ts` | `frontend/ARCHITECTURE.md` API client section |
| A new i18n namespace | Both `en.ts` and `hi.ts` (mandatory) |
| A new Zustand slice | `frontend/ARCHITECTURE.md` state section |
| A new MSW handler | `mocks/handlers/<domain>.ts` + reference from the page that uses it |

Run `/doc-feature <feature>` to update all the right places at once.
