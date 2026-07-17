# Public Site — Claude Code Context

Refer to the `document-fullstack-codebase` skill (`references/frontend-standards.md`) for detailed public site styling rules, i18n localization patterns, data-fetching hook standards, and component templates.

## Local Page Inventory

| Path | File | Status |
|---|---|---|
| `/`            | `page.tsx` (redirect → `/home`) | ✅ |
| `/home`        | `home/page.tsx` — landing with carousel + banners | ✅ |
| `/specialties` | `specialties/page.tsx` | ✅ |
| `/hospitals`   | `hospitals/page.tsx` | ✅ |
| `/hospitals/[slug]` | `hospitals/[slug]/page.tsx` | ✅ |
| `/doctors`     | `doctors/page.tsx` (filters & sorting) | ✅ |
| `/doctors/[id]`| `doctors/[id]/page.tsx` (profile & booking) | ✅ |
| `/appointments`| `appointments/page.tsx` (guest booking wizard) | ✅ |
| `/staff-login` | `staff-login/page.tsx` | ✅ |
| `/grievance`   | `grievance/page.tsx` | ✅ |
| `/blood-availability` | `blood-availability/page.tsx` — public blood-stock widget + donor CTA (`bloodBankApi.publicAvailability`) | ✅ |
| `/feedback/[token]` | `feedback/[token]/page.tsx` — tokenised patient survey wizard (`feedbackPublicApi`); no auth, single-use token is the capability | ✅ |

## Local Invariants

1. **No Auth Requirements:** Do not import auth hooks or read patient JWT identifiers. Pages must load for unauthenticated visitors.
2. **SEO-friendly Structure:** Use semantic HTML tags and default to Server Components, adding `'use client'` only where interactive logic is needed.
3. **i18n Namespace:** Ensure all user-visible strings are loaded via `t.*` dictionary selectors.

## When to update

Adding a new public page → list it in the table above and in [`frontend/ARCHITECTURE.md §10`](../../ARCHITECTURE.md#10-public-site--page-map).
