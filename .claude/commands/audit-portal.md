---
description: Verify a portal follows its own scoped CLAUDE.md (cache keys, AdminGuard wrap, i18n parity, HITL gates)
argument-hint: <portal: public|portal|doctor|admin|frontdesk|lab|blood-bank|employee|command-centre>
---

# /audit-portal

Read-only audit. Verifies every page in a portal follows the rules
declared in that portal's `CLAUDE.md`. Use before merging a large
portal PR or after a refactor.

## Argument
- `$1` (portal) — any live route group (`public` / `portal` / `doctor` /
  `admin` / `frontdesk` / `lab` / `blood-bank` / `employee` /
  `command-centre`) or an `(admin)` sub-portal (`hr`, `inventory`)

## Workflow

1. **Load the scoped doc:**
   - Read `frontend/app/(<portal>)/CLAUDE.md` — these are the rules
     this audit enforces

2. **Inventory pages:**
   - `find frontend/app/(<portal>) -name page.tsx`
   - For each page file, run the checks for that portal type below

3. **Checks per portal**

   ### `(public)`
   - [ ] No `useRequireAuth()` import (public site is public)
   - [ ] No `useAppStore((s) => s.patientId)` usage
   - [ ] No calls to `portalApi.*` / `caregiverApi.*` (patient-only)
   - [ ] All visible strings via `t.*` (no hard-coded marketing copy)
   - [ ] Cards use the transformer functions (`toSpecialty`, `toHospitalSummary`, `toDoctorCard`) — backend `name_en` shapes never leak to JSX

   ### `(portal)` (patient)
   - [ ] Page either calls `useRequireAuth()` or sits under `PatientShell`
   - [ ] Every `useQuery` whose data depends on patient context has `acting ?? "self"` suffix in the cache key
   - [ ] Patient-id-in-URL endpoints (billing/labs/Rx) compose `acting ?? selfPatientId`
   - [ ] Uses `PortalPageHero` for the page header
   - [ ] Uses `PortalEmptyState` for empty states
   - [ ] i18n strings via `t.portal.*` namespace
   - [ ] No bespoke `<header>` / `<nav>` (shell handles them)

   ### `(doctor)`
   - [ ] AI streaming output wrapped in `<AIOutputReview>`
   - [ ] No mutation on a `SIGNED` note (amendments only)
   - [ ] Sticky `AICopilotSidebar` uses `position: sticky` only on `lg:+`
   - [ ] i18n strings via `t.doctor.*` namespace
   - [ ] `streamSSE<T>()` calls pass an `AbortController.signal`

   ### `(admin)`
   - [ ] Every page wraps in `<AdminGuard allow={[...]}>`
   - [ ] No imports from `(portal)` (patient code is separate)
   - [ ] Uses `t.<portal>.*` namespace
   - [ ] Live-feel dashboards have `refetchInterval: 30_000`
   - [ ] Status badges use shadcn `<Badge>` variants (no inline colour hex)

   ### Other groups (`frontdesk`, `lab`, `blood-bank`, `employee`,
   `command-centre`, `hr`, `inventory`)
   - Enforce the "Local Invariants" list in that group's own `CLAUDE.md`
     verbatim — each declares its guard wrap, i18n namespace, polling
     cadence, and HITL gates.

4. **i18n parity check:**
   - For every `t.<portal>.<key>` referenced in pages, verify the same
     key exists in BOTH `lib/i18n/en.ts` and `lib/i18n/hi.ts`
   - Report missing keys with file:line

5. **TypeScript / lint sanity:**
   - `cd frontend && npm run typecheck 2>&1 | grep "(portal)"` (or relevant group)
   - Report any NEW errors (ignore the pre-existing drift in
     `portal/page.tsx` line 122/156 and `lib/i18n/hi.ts` per
     `docs/known_issues.md` (§7.5))

## Output

Report:
- Pages audited (count)
- ✅ Compliant rules
- ❌ Violations (file:line + rule)
- 📝 Suggestions (e.g. "page X uses bespoke header — consider PortalPageHero")
- i18n parity gaps (table of missing keys)

Do NOT auto-fix. The user reviews violations and decides which to
address. If they ask for fixes, do them in a separate edit pass.

## Anti-patterns this command catches

- Cache-key drift (the May-26 bug class) — caregiver context not in key
- AdminGuard missing on a new staff page
- i18n parity break
- AI auto-save (HITL gate bypassed)
- Cross-portal imports
- Hard-coded copy
- Inline styles for layout
