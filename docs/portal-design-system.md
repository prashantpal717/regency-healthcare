# Regency Healthcare — Portal Design System & Benchmark

**Status:** Canonical. Every staff/patient portal (existing and future) must
follow this. The **Patient Portal** (`app/(portal)`) is the reference
implementation — when in doubt, open it and copy the pattern.

> **Golden rule:** Colour/accent is the *only* thing a portal may change.
> Structure, chrome, the profile dropdown, spacing, typography, animation,
> loading/empty states, and behaviour are **identical** across all portals.
> A user moving between portals should feel like one product.

---

## 1. Reference files (copy these, don't reinvent)

| Concern | Canonical source |
|---|---|
| Shell (sidebar + header + main) | `components/patient/shell/PatientShell.tsx` · `DoctorShell.tsx` |
| **Profile dropdown (chip → menu)** | `components/patient/PatientUserMenu.tsx` (patient) · `components/layout/StaffUserMenu.tsx` (doctor/front-desk/lab) · `components/layout/PortalLogoBar.tsx` (admin group) |
| **Page entrance animation** | `components/layout/PageTransition.tsx` (wraps every shell's `<main>`) |
| Sidebar | `components/patient/shell/PatientSidebar.tsx` · `DoctorSidebar.tsx` |
| Header (breadcrumb + actions) | `components/patient/shell/PatientHeader.tsx` |
| Notification bell | `PatientHeader.tsx` → `PatientNotificationBell` |
| Page header (eyebrow/title) | `components/frontdesk/PageHeader.tsx` |
| Sign-out behaviour | `lib/hooks/useSignOut.ts` |
| Route guard | `components/layout/AdminGuard.tsx` |

---

## 2. Shell layout (every authenticated portal)

```tsx
<Guard>                                            {/* AdminGuard / role guard */}
  <div className="min-h-screen flex w-full max-w-[100rem] mx-auto">
    <PortalSidebar />                              {/* w-64, hidden lg:flex */}
    <div className="flex-1 flex flex-col min-w-0">
      <PortalHeader />                             {/* sticky top-0 z-30 */}
      <PortalMobileNav />                          {/* lg:hidden */}
      <main id="main-content" className="flex-1 px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        {children}
      </main>
    </div>
  </div>
</Guard>
```

Non-negotiables:
- **Centred** with `max-w-[100rem] mx-auto` — never full-bleed.
- Main padding is **exactly** `px-4 sm:px-6 lg:px-8 py-6 sm:py-8`.
- The public site `Navbar` is **never** rendered inside an authenticated portal.
- Add `print:hidden` to sidebar + header so printed invoices/reports are clean.

---

## 3. Sidebar

```
w-64 shrink-0 hidden lg:flex flex-col border-r bg-background h-screen sticky top-0 print:hidden
```

- **Brand chip** (top, `p-4 border-b`): `<LogoMark size="sm" />` + `<LogoText />`
  + a portal eyebrow (`text-[9px] font-semibold tracking-wider uppercase text-{accent}-600`).
- **Nav items**: `flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium`.
  - Active: `bg-{accent}-500/10 text-{accent}-700` + a trailing
    `<ChevronRight className="h-3.5 w-3.5 text-{accent}-600" />`.
  - Idle: `text-muted-foreground hover:bg-accent hover:text-accent-foreground`.
  - Active match is prefix-based (`pathname === href || pathname.startsWith(href + "/")`);
    pass `exact: true` for index routes that must not stay highlighted on children.
- **Footer** (`p-3 border-t`): a single muted "← Staff Portal" / hub link.
  **No Sign Out in the sidebar** — it lives in the profile dropdown (§5).

Below `lg`, the sidebar is hidden and replaced by a mobile nav (drawer or a
horizontal pill strip) triggered from a hamburger in the header.

---

## 4. Header

```
sticky top-0 z-30 flex items-center justify-between gap-3 border-b
bg-background/90 backdrop-blur px-4 sm:px-6 py-3 print:hidden
```

- **Left:** mobile hamburger (`<lg` only) + **breadcrumb**
  (`Portal name › Section`). Last crumb `font-semibold text-foreground`,
  ancestors `text-muted-foreground`, separated by `ChevronRight h-3.5`.
- **Right actions, in this order:**
  1. Context switcher / scope picker if the portal has one
     (patient = "Manage someone" `ProfileSwitcher`; front desk = hospital pill).
  2. **Notification bell** (if the portal has notifications).
  3. **Profile dropdown** (§5) — always last, far right.
- **There is no standalone "Sign Out" button in the header.** It was removed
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
  (e.g. `/staff-login?portal=lab`).
- Staff portals can reuse `PortalLogoBar`'s menu wholesale; bespoke shells
  (doctor/front-desk/lab) should render an equivalent `*UserMenu` that mirrors
  this exactly.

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

Structure is shared; **accent is per-portal**. Use the accent token in: sidebar
eyebrow + active state, profile-chip tint, page-header eyebrow, primary KPI gradient.

| Portal | Accent | Route | Profile dropdown? |
|---|---|---|---|
| Patient | `blue` | `/portal` | ✅ benchmark (`PatientUserMenu`) |
| Doctor | `emerald` | `/doctor` | ✅ via `StaffUserMenu` |
| Operations / Admin | `blue` | `/operations` | ✅ via `PortalLogoBar` |
| Pharmacy | `amber` | `/pharmacy` | ✅ via `PortalLogoBar` |
| Nurse | `pink` | `/nurse` | ✅ via `PortalLogoBar` |
| Billing & Payments | `emerald` | `/billing/dashboard` | ✅ via `PortalLogoBar` |
| Front Desk | `violet` | `/frontdesk` | ✅ via `StaffUserMenu` |
| Lab & Pathology | `teal` | `/lab` | ✅ via `StaffUserMenu` |

---

## 11. i18n (mandatory)

- Every user-facing string lives under `t.<portal>.*` in **both**
  `lib/i18n/en.ts` and `lib/i18n/hi.ts` — keys must match 1:1 (parity is
  enforced; a drift is a bug). Wrap Devanagari in `font-hindi` where the
  design calls for it.

---

## 12. New-portal compliance checklist

Before a portal ships, confirm:

- [ ] Centred shell (`max-w-[100rem] mx-auto`), sidebar + sticky header + `main` padding match §2.
- [ ] Sidebar: brand chip, accent active state + `ChevronRight`, hub link footer, **no Sign Out**.
- [ ] Header: breadcrumb left; right = [context picker?] → [bell?] → **profile dropdown** last.
- [ ] **Profile dropdown** matches §5 exactly: chip (avatar + name + secondary + chevron) →
      dropdown (identity header + Portal home + My Profile + **Logout via `useSignOut`**).
- [ ] **No standalone Sign Out** anywhere in header or sidebar.
- [ ] Page headers via shared `PageHeader` (§6).
- [ ] KPI cards per §7; gradient highlight for the hero metric.
- [ ] Animations per §8; Skeleton loading + specific empty states (§9).
- [ ] Mobile: sidebar `hidden lg:flex`, hamburger + mobile nav present.
- [ ] Route guard wraps the shell; login redirect uses `?portal=<slug>`.
- [ ] i18n parity (en + hi).
- [ ] Only the accent colour differs from this spec.

---

## 13. Compliance status

All portals now comply with §5 (profile dropdown) and §8 (page entrance).

| Portal | Profile dropdown | Page entrance |
|---|---|---|
| Patient | ✅ `PatientUserMenu` | ✅ per-section `animate-in` (benchmark) |
| Doctor | ✅ `StaffUserMenu` | ✅ `PageTransition` (DoctorShell) |
| Front Desk | ✅ `StaffUserMenu` | ✅ `PageTransition` (shell layout) |
| Lab & Pathology | ✅ `StaffUserMenu` | ✅ `PageTransition` (shell layout) |
| Operations / Pharmacy / Nurse / Grievance / Billing / Staff-portal | ✅ `PortalLogoBar` | ✅ `PageTransition` (`(admin)/layout.tsx`) |

History: Doctor / Front Desk / Lab previously shipped a standalone "Sign Out"
button + plain chip — consolidated into `StaffUserMenu` (M19.11). Page-entrance
animation was added platform-wide via `PageTransition` at the same time.

---

*Owner: frontend. Keep this file in sync with `PatientUserMenu.tsx` — if the
benchmark changes, update here and roll the change across all portals.*
