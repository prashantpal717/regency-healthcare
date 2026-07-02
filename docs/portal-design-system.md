# Regency Healthcare — Portal Design System & Benchmark

**Status:** Canonical. Every staff/patient portal (existing and future) must
follow this. **Staff portals** all render the unified
`components/staff/shell/StaffShell.tsx` (staff-portals redesign, Jul 2026) —
a new staff surface is a registry entry, not a new shell. The **Patient
Portal** (`app/(portal)`) remains the reference for patient-facing chrome.

> **Golden rule:** Colour/accent is the *only* thing a portal may change.
> Structure, chrome, the profile dropdown, spacing, typography, animation,
> loading/empty states, and behaviour are **identical** across all portals.
> A user moving between portals should feel like one product.

---

## 1. Reference files (copy these, don't reinvent)

| Concern | Canonical source |
|---|---|
| Staff shell (rail + topbar + drawer + palette) | `components/staff/shell/StaffShell.tsx` |
| **Portal registry (accent · icon · roles · nav trees)** | `lib/staff/registry.ts` — sidebar, breadcrumbs, drawer, palette, and the hub all render from it |
| Patient shell | `components/patient/shell/PatientShell.tsx` |
| **Profile dropdown (chip → menu)** | `components/patient/PatientUserMenu.tsx` (patient) · `components/layout/StaffUserMenu.tsx` (all staff, rendered by `StaffTopbar`) |
| **Page entrance animation** | `components/layout/PageTransition.tsx` (wrapped by `StaffShell`'s `<main>`) |
| Staff sidebar / topbar / drawer / palette | `components/staff/shell/StaffSidebar.tsx` · `StaffTopbar.tsx` · `StaffMobileDrawer.tsx` · `CommandPalette.tsx` |
| Notification bell | portal-specific, slotted via `StaffShell`'s `bell` prop (doctor `NotificationBell`, ESS `EmployeeNotificationBell`) |
| Page header / KPI / status / empty primitives | `components/staff/kit.tsx` (`StaffPageHeader`, `StatCard`, `StatusPill`, `EmptyState`) · legacy `components/frontdesk/PageHeader.tsx` |
| Sign-out behaviour | `lib/hooks/useSignOut.ts` |
| Route guard | `components/layout/AdminGuard.tsx` (+ per-portal guards) — always wraps *outside* the shell |

---

## 2. Shell layout (every authenticated staff portal)

```tsx
<Guard>                                   {/* role guard — outside the shell */}
  <StaffShell
    portalId="lab"                        {/* registry entry drives everything */}
    bell={<NotificationBell />}           {/* optional topbar bell slot */}
    contextSlot={<HospitalSelector />}    {/* optional scope picker slot */}
  >
    {children}
  </StaffShell>
</Guard>
```

`StaffShell` renders: dark rail (≥ lg) · glass topbar · mobile drawer (< lg)
· Ctrl/⌘+K command palette · `<main id="main-content">` with a centred
`max-w-[90rem]` content column, `px-4 sm:px-6 lg:px-8 py-6 sm:py-8` padding,
and `PageTransition`. Portals whose registry nav is empty (the `hub`
pseudo-portal) get topbar-only chrome.

Non-negotiables:
- The public site `Navbar` is **never** rendered inside an authenticated portal.
- Rail + topbar carry `print:hidden` so printed invoices/reports are clean.
- Nav changes go in `lib/staff/registry.ts` — never fork the shell per portal.

---

## 3. Sidebar (the dark rail)

`StaffSidebar` — deep-slate rail (`.dark`-scoped `bg-slate-950`) with a soft
per-portal accent glow behind the brand block:

- **Brand block** (`p-4 border-b border-white/10`): `<LogoMark size="sm" />`
  + `<LogoText />` + the portal name as an accent eyebrow
  (`text-[9px] tracking-[0.18em] uppercase` in the registry accent).
- **Grouped nav**: uppercase `text-slate-500` section labels; items are
  `rounded-lg px-3 py-2 text-[13px] font-medium`.
  - Active: accent tint (`ACCENTS[accent].railActive`) + a 4px accent bar on
    the item's left edge (`railIndicator`).
  - Idle: `text-slate-400 hover:text-slate-100 hover:bg-white/5`.
  - Active match is prefix-based; set `exact: true` in the registry for index
    routes that must not stay highlighted on children.
  - `ready: false` renders the item disabled with a lock ("coming soon").
- **Footer** (`border-t border-white/10`): "All portals" hub link + the
  collapse toggle (icon-only rail, persisted to localStorage).
  **No Sign Out in the sidebar** — it lives in the profile dropdown (§5).

Below `lg` the rail is hidden; the hamburger opens `StaffMobileDrawer`,
which renders the identical grouped nav as a left slide-over.

---

## 4. Topbar

`StaffTopbar` — `sticky top-0 z-30 border-b bg-background/80 backdrop-blur-md
print:hidden`, `h-14`. Fixed order, learned once:

1. **Left:** mobile hamburger (`<lg`) + **breadcrumb** (`Portal › Page`,
   resolved from the registry — longest matching nav href wins). Hub-chrome
   portals show the brand lock-up instead.
2. **Global search button** — visible entry into the command palette
   (also Ctrl/⌘+K). Never remove it; it is the primary path for
   non-technical staff.
3. **Live clock** (≥ xl) · **`LanguageToggle`** (every staff portal).
4. Optional **context slot** (front desk hospital pill) · **bell slot**.
5. **Profile dropdown** (§5) — always last, far right.

**There is no standalone "Sign Out" button in the header.** It was removed
from the patient portal on purpose; every portal follows suit.

---

## 5. ⭐ Profile dropdown — the signature pattern

This is the single most important consistency rule. Profile, portal-home,
and **Logout all live inside one chip→dropdown** at the top-right. Reference:
`PatientUserMenu.tsx`.

### 5.1 The chip (closed state)

```
flex items-center gap-2 px-3 py-1.5 rounded-full
bg-{accent}-500/5 border border-{accent}-500/15 hover:bg-{accent}-500/10 transition-colors
focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-{accent}-500/40
```
Contents: avatar circle (`h-6 w-6 rounded-full bg-{accent}-500/15` + role icon)
→ two stacked lines (**name** `text-xs font-semibold`, secondary `text-[10px]
text-muted-foreground` = phone for patients / role label for staff) →
`<ChevronDown className="h-3.5 w-3.5 transition-transform" />` that gets
`rotate-180` when open.

### 5.2 The dropdown (open state)

```
absolute right-0 top-full mt-2 w-56 z-50 rounded-lg border bg-background shadow-lg
animate-in fade-in slide-in-from-top-1 duration-150
```
Structure:
1. **Identity header** (`px-3 py-2.5 border-b`): name + secondary line repeated.
2. **Menu items** (`p-1`, each `flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm`):
   - **Portal home** → the portal root (`hover:bg-accent`).
   - **My Profile** → the profile/settings page (`hover:bg-accent`).
   - **Logout** → `text-muted-foreground hover:bg-destructive/10 hover:text-destructive`,
     calls `useSignOut()` (revokes the refresh token server-side, clears the
     store, redirects to the right login).

### 5.3 Required behaviours

- Toggles on chip click; `aria-haspopup="menu"`, `aria-expanded`, items `role="menuitem"`.
- Closes on **outside click**, **Escape**, and **route change**.
- Logout goes through `useSignOut(defaultRedirect)` — never a raw
  `clearAuth()` or `window.location`. Pass the portal's login as the redirect
  (e.g. `/staff-login?portal=lab`) — on staff portals this comes from the
  registry's `loginRedirect`.
- `StaffTopbar` renders `StaffUserMenu` with the portal's registry accent on
  every staff surface — portals never mount their own copy.

---

## 6. Page header (inside `main`)

Use a shared `PageHeader` (see `components/frontdesk/PageHeader.tsx`):

```
eyebrow:   text-[11px] sm:text-xs font-bold tracking-[0.2em] text-{accent}-600 mb-2
title:     text-2xl sm:text-3xl font-bold tracking-tight
subtitle:  text-sm sm:text-base text-muted-foreground mt-2 max-w-2xl
```
Optional right-aligned `action` slot. Wrap Hindi text in `font-hindi` when
`isHindi`.

---

## 7. KPI / stat cards

```tsx
<Card className="hover:shadow-md transition-shadow">
  <CardContent className="p-5">
    <div className="flex items-center justify-between mb-3">
      <p className="text-[11px] font-semibold tracking-wider uppercase text-muted-foreground">{label}</p>
      <span className="h-9 w-9 rounded-lg flex items-center justify-center bg-{c}-500/10">
        <Icon className="h-4 w-4 text-{c}-600" />
      </span>
    </div>
    {isLoading ? <Skeleton className="h-9 w-12" /> : <p className="text-3xl font-bold tabular-nums">{value}</p>}
  </CardContent>
</Card>
```
- Label **on top**, icon chip top-right, value `text-3xl font-bold tabular-nums`.
- A "highlight" / primary metric uses a gradient card:
  `bg-gradient-to-br from-{accent}-500/10 via-background to-background ring-1 ring-{accent}-500/20`.
- Grids: `grid gap-3 sm:gap-4 grid-cols-2 sm:grid-cols-3 xl:grid-cols-6` (scale columns to count).

---

## 8. Animation & micro-interactions (UX polish)

| Element | Effect |
|---|---|
| **Page content (on every navigation)** | `animate-in fade-in slide-in-from-bottom-3 duration-500` — apply via the shared `<PageTransition>` wrapping the shell's `<main>` (keyed by `pathname` so it replays on each route change). Every portal must mount it. |
| Dropdowns / popovers | `animate-in fade-in slide-in-from-top-1 duration-150` |
| Chevron on open | `transition-transform` + `rotate-180` |
| Cards | `hover:shadow-md transition-shadow`; tiles add `hover:-translate-y-0.5` |
| Action tiles / list rows | `hover:border-{accent}-400 hover:bg-{accent}-50/40 transition-colors` |
| Notification bell | icon `group-hover:scale-110`; unread = `motion-safe:animate-ping` rose halo + gradient badge |
| Buttons (busy) | `<Loader2 className="animate-spin" />` + label swap ("Saving…") |
| Loading blocks | always `<Skeleton>` placeholders, never a bare spinner page |
| Active nav | accent tint + `ChevronRight` |

Respect `motion-safe:` for anything that loops (e.g. `animate-ping`).

---

## 9. Loading & empty states

- **Loading:** `<Skeleton>` shaped like the final content (cards, rows, KPI numbers).
- **Empty:** a centred muted line inside a `<Card>` — e.g.
  `No appointments scheduled for this hospital today.` Keep the copy specific.
- **Error (mutation):** inline alert (`border-rose-300 bg-rose-50 text-rose-700`
  with an `AlertTriangle`), parse the API `detail`, fall back to a friendly string.

---

## 10. Colour / accent policy

Structure is shared; **accent is per-portal** and lives in one place: the
portal's entry in `lib/staff/registry.ts` (`ACCENTS` map — literal Tailwind
classes for the rail active state, glow, eyebrow, tile chips, and light-canvas
tints). The same accent key feeds `StaffUserMenu`'s chip.

| Portal | Accent | Route |
|---|---|---|
| Patient | `blue` | `/portal` (own chrome — `PatientUserMenu`) |
| Doctor | `emerald` | `/doctor` |
| Front Desk | `violet` | `/frontdesk` |
| Lab & Pathology | `teal` | `/lab` |
| Blood Bank | `rose` | `/blood-bank` |
| Employee (ESS) | `blue` | `/employee` |
| Pharmacy | `amber` | `/pharmacy` |
| Billing & Payments | `emerald` | `/billing/dashboard` |
| HR & Workforce | `indigo` | `/hr` |
| Inventory | `orange` | `/inventory` |
| Operations | `blue` | `/operations` |
| Nurse | `pink` | `/nurse` |
| Grievance | `rose` | `/admin/grievances` |
| AI Analytics | `sky` | `/analytics` |
| Command Centre | `cyan` | `/command-centre` |

---

## 11. i18n (mandatory)

- Every user-facing string lives under `t.<portal>.*` in **both**
  `lib/i18n/en.ts` and `lib/i18n/hi.ts` — keys must match 1:1 (parity is
  enforced; a drift is a bug). Wrap Devanagari in `font-hindi` where the
  design calls for it.

---

## 12. New-portal compliance checklist

Adding a staff portal is a **registry entry**, not a new shell. Before it
ships, confirm:

- [ ] Registry entry in `lib/staff/registry.ts`: id, accent, icon, `homeHref`,
      `loginRedirect` (`?portal=<slug>` where a branded login exists), roles
      (mirrors the guard), grouped nav (`exact` on index routes, `ready: false`
      for unshipped modules), hub group + tile order.
- [ ] Layout = guard wrapping `<StaffShell portalId="…">`; bell/context via
      the shell's slots — never a second header, sidebar, or Sign Out button.
- [ ] `(admin)`-group sub-portals: add the route prefix to `SECTION_PORTALS`
      in `app/(admin)/layout.tsx`.
- [ ] Page headers / KPI cards / status pills / empty states via
      `components/staff/kit.tsx` (§6–§9 stay the spec for their look).
- [ ] i18n parity (en + hi) — nav labels resolve from the dictionary; the hub
      tile reuses `t.staffPortal.cards.<key>`.
- [ ] Only the accent colour differs from this spec.

---

## 13. Compliance status

Since the staff-portals redesign (Jul 2026) every staff surface renders the
unified `StaffShell` — profile dropdown (§5), page entrance (§8), search /
command palette, mobile drawer, and language toggle come with it for free:

| Portal(s) | Chrome |
|---|---|
| Patient | ✅ own `PatientShell` + `PatientUserMenu` (patient benchmark) |
| Doctor | ✅ `StaffShell` via `DoctorShell` delegate (keeps `NotificationBell`) |
| Employee (ESS) | ✅ `StaffShell` (keeps `EmployeeNotificationBell`) |
| Front Desk | ✅ `StaffShell` (hospital picker in the context slot) |
| Lab / Blood Bank / Command Centre | ✅ `StaffShell` from their layouts |
| Pharmacy / Billing / HR / Inventory / Operations / Nurse / Grievance / Analytics | ✅ path-aware `StaffShell` in `(admin)/layout.tsx` |
| Staff hub + `/staff/profile` | ✅ topbar-only `hub` chrome |
| Pharmacy counter display | ✅ deliberately bare (TV board) |

History: portals previously shipped five hand-cloned shells + the
`PortalLogoBar` top bar (all removed in the redesign); before that, Doctor /
Front Desk / Lab had standalone "Sign Out" buttons — consolidated into
`StaffUserMenu` (M19.11), and `PageTransition` was added platform-wide at the
same time.

---

*Owner: frontend. Staff chrome changes go through `StaffShell` +
`lib/staff/registry.ts`; keep the patient side in sync with
`PatientUserMenu.tsx`. If the benchmark changes, update here and roll the
change across all portals.*
