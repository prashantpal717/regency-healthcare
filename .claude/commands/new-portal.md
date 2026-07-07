---
description: Bootstrap a brand-new portal folder (frontend + scoped CLAUDE.md + sample page)
argument-hint: <portal-name: super-admin|vendor|cssd|referral|dietitian|...>
---

# /new-portal

Bootstrap a fresh portal — full folder, chrome, scoped `CLAUDE.md`,
sample page, MSW handler stub, and all integration points.

Use this for the planned-but-not-yet-built portals — the ⬜ rows in
`docs/portals.md` (e.g. super-admin, vendor/supplier, CSSD, referral,
dietitian) — or any future portal added later.

## Argument
- `$1` (portal name) — kebab-case (`super-admin`, `vendor`, `cssd`,
  `referral`, `dietitian`)

## Workflow

1. **Decide placement** with the user:
   - Most staff portals → `frontend/app/(admin)/<name>/`
   - Patient-facing additions → `frontend/app/(portal)/portal/<name>/`
   - Doctor-facing additions → `frontend/app/(doctor)/doctor/<name>/`

2. **Frontend scaffold:**
   a. Create folder + `page.tsx` (dashboard placeholder with
      `<AdminGuard allow={[<name>]}>` for staff portals)
   b. Create `<name>/CLAUDE.md` — copy the relevant route-group
      `CLAUDE.md` structure (hard rules / page inventory / shell /
      anti-patterns / when-to-update) and customise for this portal
   c. Add `t.<name>.*` namespace to `lib/i18n/en.ts` AND `hi.ts` with
      at minimum: `title`, `subtitle`, `noData`, `loading`
   d. Add a card to `app/(admin)/staff-portal/page.tsx` linking to
      the new portal (staff portals only)

3. **Auth integration (staff portals):**
   a. Extend `StaffRole` in `lib/store.ts` with the new role string
   b. Add `PORTAL_ROLES.<name>` to `app/(public)/staff-login/page.tsx`
   c. Add `PORTAL_ICON.<name>` with a Lucide icon
   d. Add `PORTAL_ICONS.<name>` + role label in
      `components/layout/PortalHeader.tsx`
   e. Add MSW handler for staff login in `mocks/handlers/auth.ts`

4. **API client stub:**
   - Add `<name>Api` block in `lib/api.ts` with typed methods
     (start with `dashboard()` + whatever the placeholder needs)
   - Define request + response interfaces

5. **MSW handler:**
   - Add handlers inline in `frontend/mocks/handlers.ts`, or create a
     `frontend/mocks/handlers/<name>.ts` split and import it into the
     `handlers.ts` barrel
   - The page must work standalone with `npm run dev:mock`

6. **Backend (optional — flag if deferring):**
   - If backend isn't part of this scope, leave a `TODO(owner):` in
     the portal's `CLAUDE.md` and the MSW handler explaining the swap
   - Otherwise run `/add-endpoint <name>` for each surface needed

7. **Document the new portal (when requested):**
   - Update `docs/portals.md` portal inventory table — flip from
     ⬜ Planned to ✅ Live or 🟡 UI-only
   - Update `frontend/ARCHITECTURE.md` §1 route-groups table + the
     relevant feature-map section
   - Update `docs/features_delivered.md` + `docs/changelog.md`

8. **Verify:**
   - `cd frontend && npm run typecheck && npm run lint`
   - `cd frontend && npm run dev:mock` — visit the new page, confirm it loads

## Rules to honour

- Mimic the closest existing portal's structure — don't invent new
  conventions per portal
- `AdminGuard` wraps every page (staff portals)
- i18n parity enforced
- Cache keys follow the right convention for the portal type
- Scoped `CLAUDE.md` written even if the portal is bare — it's where
  future conventions will land

## Output

Summarise:
- Folder created
- Files added (count + path)
- Auth integration touch-points
- MSW handler endpoints
- Doc updates
- Verification result
- TODOs left behind (esp. backend swap if deferred)
