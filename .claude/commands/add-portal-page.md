---
description: Scaffold a new frontend portal page with all conventions baked in
argument-hint: <portal: public|portal|doctor|admin|frontdesk|lab|blood-bank|employee|command-centre> <page-name>
---

# /add-portal-page

Scaffold a new page inside an existing portal, applying every
convention from the portal's `CLAUDE.md` automatically.

## Arguments
- `$1` (portal) — any live route group: `public` / `portal` / `doctor` /
  `admin` / `frontdesk` / `lab` / `blood-bank` / `employee` /
  `command-centre` (for `(admin)` sub-portals like `hr` or `inventory`,
  pass `admin` and say which sub-portal)
- `$2` (page name) — folder name (e.g. `vitals`, `wards`, `inventory-stock`)

## Workflow

1. **Confirm scope:**
   - Which route group?
   - Auth: anonymous / patient / doctor / specific staff role?
   - Cache key includes `acting ?? "self"`? (mandatory if patient portal)
   - Backend endpoint exists, or stubbing with MSW today?
   - i18n namespace it slots into (e.g. `t.portal.<feature>`)?

2. **Read the right scoped doc first** to confirm conventions — every route
   group has its own `frontend/app/(<group>)/CLAUDE.md` (public, portal,
   doctor, admin, frontdesk, lab, blood-bank, employee, command-centre),
   and `(admin)` sub-portals add `(admin)/hr/CLAUDE.md` /
   `(admin)/inventory/CLAUDE.md`. Notable per-group rules:
   - `(portal)` — caregiver cache-key rule (auto-loads from `.claude/rules/`)
   - `(doctor)` — HITL gates, sticky sidebar
   - `(admin)` and staff groups — `AdminGuard` + `StaffShell` registry

3. **Scaffold the page** at `frontend/app/(<portal>)/<...>/<page-name>/page.tsx` with:
   - `"use client"` if interactive
   - `useRequireAuth()` (patient portal) OR `<AdminGuard allow={[role]}>` (admin) OR none (public)
   - `useI18n()` for strings
   - `useQuery` with the right cache key (caregiver suffix for patient pages)
   - `PortalPageHero` (patient portal) or appropriate header
   - `Skeleton` for loading, `PortalEmptyState` for empty (patient portal)
   - Tailwind classes only (no inline styles)

4. **Add i18n keys** to BOTH `lib/i18n/en.ts` and `lib/i18n/hi.ts`. The page will fail type-check if Hindi is missing.

5. **Add API client function** in `lib/api.ts` if calling a new endpoint:
   - Define request + response TypeScript interfaces (mirror backend Pydantic).
   - Add to the right `xxxApi` block.
   - For backend `name_en` / `name_hi` shapes, add a transformer.

6. **Add MSW handler** to the `mocks/handlers.ts` barrel (inline, or a `mocks/handlers/<domain>.ts` split imported there) if backend isn't ready.

7. **Add sidebar link** if the page belongs in the portal nav:
   - Patient: `frontend/components/patient/shell/PatientSidebar.tsx`
   - Doctor: `frontend/components/doctor/shell/DoctorSidebar.tsx`
   - Admin: `frontend/app/(admin)/staff-portal/page.tsx` card grid

8. **Verify:** `cd frontend && npm run typecheck && npm run lint`

9. **Document:**
   - List the page in the portal's `CLAUDE.md` page-inventory table
   - List in `frontend/ARCHITECTURE.md` (§9 patient / §8 doctor / §11 admin / §10 public)
   - Update `docs/features_delivered.md` (when requested) if it's a new feature

## Rules to honour

- No bespoke headers / empty states — reuse `PortalPageHero` / `PortalEmptyState`.
- Caregiver cache-key suffix mandatory in `(portal)`.
- AI streaming output ALWAYS wraps in `<AIOutputReview>` in `(doctor)`.
- `<AdminGuard>` mandatory in `(admin)`.
- i18n parity is enforced by the type system — both files must compile.

## Output

When done, summarise:
- File created
- Cache key chosen
- i18n keys added
- API function (new or existing) + MSW handler if added
- Sidebar / hub entry added
- Test result
