# Public Site — Claude Code Context

Loaded when working in `frontend/app/(public)/**`. Inherits
[`frontend/CLAUDE.md`](../../CLAUDE.md).

What lives here: marketing landing, specialties / hospitals / doctor
directory, public appointment booking, staff login portal, public
grievance form.

---

## Hard rules

1. **No auth required.** Pages here must render for unauthenticated
   visitors. Don't import `useRequireAuth`. Don't call patient-only
   endpoints.
2. **Aria mounted at layout level.** The chatbot widget is in
   `(public)/layout.tsx` — don't re-mount it per page.
3. **i18n still mandatory.** Every visible string in `en.ts` + `hi.ts`.
4. **No PII collected without consent.** The appointment form captures
   minimal data + the same DPDP consent flow used in `/portal/register`.
5. **SEO-friendly defaults.** Use semantic HTML (`<main>`, `<section>`,
   `<h1>`-`<h2>` hierarchy). Server components by default — only
   `'use client'` where you need interactivity.

---

## Pages

| Path | File | Status |
|---|---|---|
| `/`            | `page.tsx` (redirect → `/home`) | ✅ |
| `/home`        | `home/page.tsx` — hero + specialties + hospitals + doctors carousel + emergency banner | ✅ |
| `/specialties` | `specialties/page.tsx` | ✅ |
| `/hospitals`   | `hospitals/page.tsx` | ✅ |
| `/hospitals/[slug]` | `hospitals/[slug]/page.tsx` | ✅ |
| `/doctors`     | `doctors/page.tsx` (filters: specialty / city / sort) | ✅ |
| `/doctors/[id]`| `doctors/[id]/page.tsx` (profile + availability + book) | ✅ |
| `/appointments`| `appointments/page.tsx` (3-step guest booking) | ✅ |
| `/staff-login` | `staff-login/page.tsx` | ✅ |
| `/grievance`   | `grievance/page.tsx` | ✅ |

---

## Conventions

### Data fetching

- Use TanStack React Query (`useQuery`) with `staleTime: 60_000` —
  landing page paints instantly on warm cache.
- Cache keys for public pages: `["public", "specialties"]`,
  `["public", "doctors", filterStringOrNull]`, etc. No caregiver
  suffix here — public pages don't have caregiver context.

### Transformers in `lib/api.ts`

Backend returns canonical `name_en` / `name_hi` shapes. The transformers
(`toSpecialty`, `toHospitalSummary`, `toDoctorCard`) collapse them to a
single `name` based on the current locale. Use the transformer, not
the raw backend type:

```ts
export const specialtiesApi = {
  list: async () => (await get<BackendSpecialty[]>("/specialties")).map(toSpecialty),
};
```

### Aria integration

Aria's widget is mounted globally. If a page wants to deep-link into a
specific Aria intent (e.g. "I'm in pain" CTA), use
`useAppStore.setState({ isAriaOpen: true })` and pass the prompt via
session storage `aria_pending_message`.

---

## Anti-patterns

- ❌ `useRequireAuth()` — public site is public.
- ❌ Reading `useAppStore((s) => s.patientId)` — visitors aren't signed in.
- ❌ Calling `/api/patients/*` endpoints — those are patient-portal only.
- ❌ Hard-coded marketing copy — go through i18n.
- ❌ Skipping the transformer and using `name_en` directly — breaks Hindi mode.

---

## When to update

Adding a new public page → list it in the table above and in
[`frontend/ARCHITECTURE.md §10`](../../ARCHITECTURE.md#10-public-site--page-map).
