# Frontend Architecture

Deep reference for the Next.js app. Read on demand. Auto-loaded rules
live in [`frontend/CLAUDE.md`](./CLAUDE.md). Delivery state + page
inventory live in the modular docs set — index at
[`../docs/README.md`](../docs/README.md).

---

## 1. Route groups

Route groups are **layout boundaries**, not URL segments. `(doctor)` adds
nothing to the URL — to get `/doctor/dashboard` you place files at
`app/(doctor)/doctor/dashboard/page.tsx`.

| Group | URL prefix | Chrome | Auth | Scoped doc |
|---|---|---|---|---|
| `(public)` | `/`, `/home`, `/doctors`, `/hospitals`, `/specialties`, `/appointments`, `/grievance`, `/staff-login` | Navbar + Footer + Aria widget | None | [`app/(public)/CLAUDE.md`](./app/(public)/CLAUDE.md) |
| `(portal)` | `/portal/*` | `PatientShell` (sidebar + header + `ManagingBanner` + mobile nav) | Patient JWT | [`app/(portal)/CLAUDE.md`](./app/(portal)/CLAUDE.md) |
| `(doctor)` | `/doctor/*` | `DoctorShell` (sidebar + header + notification bell) | Doctor JWT | [`app/(doctor)/CLAUDE.md`](./app/(doctor)/CLAUDE.md) |
| `(admin)`  | `/operations`, `/pharmacy`, `/nurse`, `/admin/grievances`, `/billing/*`, `/staff-portal`, `/staff/profile` | Navbar; each page wraps `<AdminGuard>` | Staff role-specific | [`app/(admin)/CLAUDE.md`](./app/(admin)/CLAUDE.md) |
| `(frontdesk)` | `/frontdesk/*` | `FrontDeskShell` (from `(frontdesk)/frontdesk/layout.tsx`) + `FrontDeskHospitalProvider` | `FrontDeskGuard` (`front_desk` / `admin`) | [`app/(frontdesk)/CLAUDE.md`](./app/(frontdesk)/CLAUDE.md) |
| `(lab)` | `/lab/*` + public `/lab-display` | Lab shell (`lab/layout.tsx`) wraps `<AdminGuard allow={["admin"]} portal="lab">` | Staff (`admin`; dedicated lab roles are a later slice) | [`app/(lab)/CLAUDE.md`](./app/(lab)/CLAUDE.md) |
| `(blood-bank)` | `/blood-bank/*` | Blood-bank shell (`blood-bank/layout.tsx`, rose accent) wraps `<AdminGuard allow={["admin","blood_bank_technician","blood_bank_officer"]} portal="blood-bank">` | Staff (admin + blood-bank roles) | [`app/(blood-bank)/CLAUDE.md`](./app/(blood-bank)/CLAUDE.md) |

When adding a new portal (`employee`, `inventory`, `super-admin`) run
`/new-portal <name>` — it creates the route group + chrome + scoped
`CLAUDE.md` following the established shape. The `(frontdesk)` and `(lab)`
groups were built this way (M19.10 / L1–L3) and are now live.

---

## 2. Shell components

The patient portal keeps its own chrome; **every staff portal shares one
config-driven shell** (staff-portals redesign, Jul 2026):

| Shell | File | Owns |
|---|---|---|
| `PatientShell`  | `components/patient/shell/PatientShell.tsx` | Sidebar + `PatientHeader` + `ManagingBanner` + mobile drawer + portal-route prefetch on mount |
| `StaffShell` | `components/staff/shell/StaffShell.tsx` | Unified staff chrome: dark navigation rail (`StaffSidebar` — grouped nav, accent glow, collapse-to-icons persisted to localStorage), glass topbar (`StaffTopbar` — breadcrumb · global search button · live clock · `LanguageToggle` · context/bell slots · `StaffUserMenu`), full-nav mobile drawer (`StaffMobileDrawer`), and the Ctrl/⌘+K `CommandPalette`. Everything portal-specific (accent, icon, grouped nav tree, roles, home route, login redirect) comes from **`lib/staff/registry.ts`** — the single source of truth the sidebar, breadcrumbs, drawer, palette, and the `/staff-portal` hub all render from. |
| `DoctorShell`   | `components/doctor/shell/DoctorShell.tsx`   | Thin delegate → `<StaffShell portalId="doctor">` with the doctor `NotificationBell` in the topbar bell slot. |

Route-group wiring: `(doctor)` via `DoctorShell`; `(employee)` (ESS bell),
`(frontdesk)` (hospital picker in the topbar context slot), `(lab)`,
`(blood-bank)`, and `(command-centre)` render `StaffShell` directly from
their layouts. The `(admin)` group layout is **path-aware**: it resolves the
active sub-portal from the pathname (pharmacy / billing / hr / inventory /
operations / nurse / grievance / analytics) and falls back to topbar-only
`hub` chrome for `/staff-portal` + `/staff/profile`;
`/pharmacy/counter-display` renders bare (waiting-area TV board). Route
guards are unchanged and always sit outside the shell. Shared page
primitives for staff pages live in `components/staff/kit.tsx`
(`StaffPageHeader`, `StatCard`, `StatusPill`, `EmptyState`).

Retired by the redesign: `PortalLogoBar`, `DoctorSidebar`, `DoctorHeader`
(deleted). The legacy in-page `PortalHeader` (retired M16) remains in the
tree but unimported.

### `ManagingBanner` (caregiver-only)

Renders inside `PatientShell` only when `useAppStore.activeDependentId`
is set. Sticky amber strip below the header showing "You're managing X
— every page below shows their records" with a one-click "Back to my
profile" exit (which invalidates every portal cache slot).

---

## 3. State management

| State type | Tool | Example |
|---|---|---|
| Server state (from `/api/*`) | TanStack React Query | `useQuery({ queryKey: ["portal", "vitals", acting ?? "self"], queryFn: portalApi.vitals })` |
| Auth + locale + caregiver context (survives reload) | Zustand `persist` | `useAppStore((s) => s.token)` |
| Caregiver "acting-for" context (volatile per tab) | Zustand (NOT persisted) | `useAppStore((s) => s.activeDependentId)` |
| Pure UI (modal open, hover) | `useState` | `const [open, setOpen] = useState(false)` |

### Zustand store (`lib/store.ts`)

Single store, narrow `partialize` whitelist:
```ts
partialize: (s) => ({
  language, token, refreshToken, patientId, doctorId,
  mobile, username, displayName, role,
})
```

`activeDependentId` / `activeDependentName` are intentionally NOT
persisted — a tab close resets caregiver context. `clearAuth()`
wipes them too so a new login can't inherit a previous user's
"acting-for".

### Booking-flow entry points (Aria is intentionally NOT one)

Public "Book Appointment" CTAs go directly to the doctor profile slot
picker:
- `(public)/home/page.tsx` hero → `/doctors` (pick a doctor first)
- `components/doctors/DoctorCard.tsx` per-card button → `/doctors/{id}#book`

Aria has its own in-chat `BookingFlow`, reachable by typing a booking
intent into the chat once the user is already in an Aria conversation.
The Aria booking has its own DPDP consent gate that fires when Aria is
opened — this is intentionally separate from the formal booking flow's
consent (captured at registration / per-appointment).

State diagrams for both the chat (`BookingFlow`/`ManageBookingFlow`) and
voice (`useVoiceBooking`) booking step machines, plus sample transcripts,
live in [`docs/aria-booking-flow.md`](../docs/aria-booking-flow.md) — note
this documents the actual client-side step machine, not the LangGraph
(booking was never part of that graph).

> An earlier iteration (M13) routed `/home` + `/doctors` "Book
> Appointment" CTAs through `openAriaWithBooking()` so consent + booking
> shared one gate. **Reverted in M18** — see
> [`docs/adr/0006`](../docs/adr/0006-aria-booking-consent-separation.md). Don't reintroduce; routing the
> formal booking through a chatbot's consent gate confuses users.

### Caregiver-aware cache keys

Every `["portal", *]` query key must end with `acting ?? "self"`:

```tsx
const acting = useAppStore((s) => s.activeDependentId);
useQuery({ queryKey: ["portal", "vitals", acting ?? "self"], queryFn: portalApi.vitals });
```

Why: invalidation alone leaves the cached caregiver data on screen
while the new fetch is in flight. Context as part of the key gives
each profile its own cache slot — no leak ever.

For pages that take `patient_id` in the URL (billing / lab reports /
prescriptions), the patientId is already in the key — just compose it
as `acting ?? selfPatientId` and the slot naturally pivots.

---

## 4. API client (`lib/api.ts`)

Single file, ~2,000 lines, single source of truth for:

- Every request/response TypeScript interface.
- Every API function grouped by domain (~40 `xxxApi` blocks). Common ones:
  `portalApi`, `appointmentsApi`, `caregiverApi`, `doctorAiApi`,
  `patientPrescriptionsApi`, `billingApi`, `labReportsApi`,
  `notificationsApi`, `availabilityApi`, `sessionsApi`. Newer surfaces:
  `billingConfigApi` / `billingPortalApi` / `billingClaimsApi` (Billing
  E2–E6), `labApi` (Lab portal), `frontDeskApi` (Reception), `nurseApi`
  (Nurse/IPD P0–P4 → `/api/nurse/*` + `/api/ipd/*`: dashboard, vitals, tasks,
  handovers, MAR, care-plan, I/O, escalations), `bloodBankApi` (Blood Bank
  Phases 0–3b → `/api/blood-bank/*`: donors, donations, screening, requests,
  crossmatch, transfusions, units, metrics, analytics, alerts, CSV exports,
  camps, public availability, patient `me/{card,requests}`),
  `inventoryPortalApi` (Inventory Phases 1–6 → `/api/inventory/*`: items,
  stores, batches, vendors, GRN + GS1 parse, indents, cycle counts,
  requisitions, POs, returns, reorder suggestions, expiry report, recalls +
  trace, cold-chain, controlled register, analytics, CSV-export URLs, demand
  forecasts), and the feedback-ecosystem family — `feedbackApi` (builder) /
  `feedbackPublicApi` (tokenised wizard) / `feedbackPortalApi` (patient card)
  / `feedbackEmployeeApi` (ESS surveys + recognition + my-360) /
  `feedbackGraphApi` (service edges + k-anon summaries) / `feedback360Api`
  (slates) / `feedbackDoctorApi` (ops-flags + digest) / `feedbackXmApi`
  (leadership XM) → `/api/feedback/*`.
  Per-domain ownership: [`../docs/domains/`](../docs/domains/).
- M19.9-P2B OPD booking: `sessionsApi.forDoctor` (OPD sessions +
  Teleconsult days) + `appointmentsApi.bookOpdToken` (token issuance,
  409 on full session). `AppointmentSummary` carries `token_number` /
  `estimated_visit_time` / `is_walk_in` + `waiting` / `in_consultation`
  statuses. A `del()` DELETE helper sits alongside `get`/`post`/`patch`.
- M19.9-P2C doctor queue orchestrator: `doctorQueueApi` (`today`,
  `callNext`, `complete`, `skip`, `walkIn`, `setCapacity`) +
  `QueueTodayResponse` / `QueueTokenEntry` types. Every mutation returns
  the fresh queue snapshot (cache seeded from the response).
- M19.9-P2D live tracker: `appointmentsApi.tracker` (one-shot snapshot) +
  `sessionsApi.streamUrl` (absolute SSE URL for native `EventSource`) +
  `TrackerSnapshot` / `QueueStreamEvent` types. The tracker page subscribes
  to the session stream and refetches the snapshot on each event.
- Operations command centre (Jul 2026): `operationsApi.dashboard` fetches
  the combined `OpsDashboardData` payload (`GET /api/operations/dashboard`)
  — core metrics/alerts/department-loads plus optional extended panels
  (network band, census/occupancy series, flow funnel, ED, wards, forecast,
  OT, service lines, finance) that the UI hides when absent. Alert
  lifecycle: `operationsApi.updateAlert` (acknowledge/assign/resolve) +
  `operationsApi.decideRecommendation` (HITL accept/dismiss).
- M19.9-FIX6 booking controls: `appointmentsApi.identify(phone, otp)` →
  `IdentifyResponse` (verified + patient roster). Guest bookings send a
  `GuestIdentityFields` shape (verified `phone` + `patient_id` | new
  `name`+`dob`) instead of raw OTP. `GuestBookingFields` is the shared
  2-step (verify → roster dropdown | new patient) component used by the
  public doctor page **and** the portal's OPD booking; booking guard
  rejections surface as friendly 409 messages.
- Transformer functions that map backend canonical shapes
  (`name_en` / `name_hi`) to UI-friendly shapes (`name`).
- HR Phase-3 (moat) clients: `credentialingApi` (catalogue / dossiers /
  grants), `rosteringApi` (requirements / assign / safety), `dutyApi`
  (on-call + CME), `locumApi` (engagements / sessions / decisions) — all
  `/api/hr/*`; ESS reads added to `employeeApi`
  (`my{Credentialing,Privileges,OnCall,Cme,Locum}`). Money fields are paise →
  `formatINR` at the edge.
- HR Phase-2 (talent lifecycle + AI) clients: `recruitmentApi`,
  `payrollAnomalyApi`, `performanceApi` (+ ESS `myAppraisals`/`submitSelfReview`),
  `trainingApi` (+ ESS `myTraining`), `onboardingApi`, `reimbursementApi`,
  `loanApi`, `exitApi`, `attritionApi` — `/api/hr/*` with ESS reads/writes on
  `/api/employee/me/*`. AI-drafted fields (appraisal summary, retention action,
  résumé parse) carry an `ai_*_status` (`pending → accepted/rejected`) the UI
  gates on. Money is paise → `formatINR(p, 2)`.
- **Aria-Voice Command Centre**: `voiceApi` (`/api/voice/*` → `overview`,
  `calls`, `call`, `liveSnapshot`, `health`, `liveStreamUrl`) + types
  (`VoiceCallSummary` / `VoiceCallDetail` / `VoiceAnalyticsOverview` /
  `VoiceHealth` / `VoiceLiveEvent`). Read-only dashboard surfaces; the live
  monitor uses native `EventSource(voiceApi.liveStreamUrl(token))` (JWT in
  `?token=`). Hooks in `lib/hooks/useVoice.ts` (`["voice", …]` keys, 15–20 s
  poll). See §11.9.

### `request<T>()` + `requestWithMeta<T>()`

Thin wrapper around `fetch`. Auto-attaches:
- `Authorization: Bearer <token>` (from Zustand)
- `X-Acting-For: <activeDependentId>` (omitted for `/caregiver/*` paths so caregiver-management endpoints always run against the signed-in user)
- `Content-Type: application/json`

Handles:
- 401 → single-flight token refresh, then retry the original request once
- 401 + refresh fails → hard sign-out + redirect to the right login page
- 204 → returns `undefined`
- Non-2xx → throws `ApiError` with status + body text

### SSE consumer (`lib/utils/sse.ts`)

`streamSSE<T>(url, body, onEvent, signal)` — POST-based SSE for AI
streaming. Used by every `AICopilot` component in the doctor portal
and by Aria's legacy `/chat-stream`.

The M19.9-P2D live tracker (`/portal/appointments/[id]`) instead uses the
browser's **native `EventSource`** against `GET /api/sessions/{id}/stream`
— the stream is no-auth + non-PII, so the simpler GET path applies.

---

## 5. i18n

- `lib/i18n/en.ts` is the source of truth — type inference uses it.
- `lib/i18n/hi.ts` must mirror every key (the type model enforces it,
  though some pre-existing literal-type drift exists — see
  [`docs/known_issues.md`](../docs/known_issues.md) §7.5).
- `useI18n()` hook returns `{ t, isHindi, setLanguage }`.
- Toggle persists in localStorage via Zustand.

```tsx
const { t } = useI18n();
return <h1>{t.portal.vitals}</h1>;
```

Adding a new namespace: define the shape in `en.ts`, mirror in `hi.ts`,
both files must compile (`npm run typecheck`).

---

## 6. Component organisation

```
components/
├── layout/         Navbar, Footer, MobileNav (used across (public) + admin pages)
├── guards/         AdminGuard (role gate wrapper)
├── ui/             shadcn/ui primitives (Button, Card, Dialog, Toast, Sheet, …)
├── doctor/         Doctor-portal specifics — shell/, queue/, canvas/, notes/, prescription/, ai/, ipd/, schedule/
├── patient/        Patient-portal chrome — shell/, PortalEmptyState, PortalPageHero, VitalsTrendChart
├── staff/          Unified staff chrome — shell/ (StaffShell, StaffSidebar, StaffTopbar,
│                   StaffMobileDrawer, CommandPalette) + kit.tsx (StaffPageHeader, StatCard,
│                   StatusPill, EmptyState); the portal registry lives in lib/staff/registry.ts
├── operations/     Operations Command Centre — shared.tsx (severity vocabulary, facility
│                   tabs, LIVE badge, countdown, dept-load row), kpi-cards.tsx (specialised
│                   KPI card family), panels.tsx (network band, flow funnel),
│                   service-lines.tsx (cross-portal tiles + finance pulse),
│                   alert-cards.tsx (preview row + HITL lifecycle action card)
├── caregiver/      ProfileSwitcher dropdown
├── aria/           AriaChat, AriaIcon, AriaBubble, AriaVoiceButton, ConsentDialog, LanguageSelector, BookingFlow + hooks
├── pharmacy/       LaneQueueBoard (3-lane priority board + WebAudio emergency beep),
│                   ValidationFindings (6-check pipeline UI), SubstitutionPanel (F7),
│                   EmergencyOrderModal (F5 patient + multi-drug picker)
├── doctors/        Public doctor cards (DoctorCard, DoctorFilters) + OpdBookingPanel (M19.9-P2B OPD token picker + arrival window)
├── voice/          Command Centre — LiveCallMonitor, CallHistory, CallDetailDialog, AnalyticsOverview, AgentHealth, pills, format
└── specialty/      Specialty grid pieces
```

Convention: one file per concept. Compound components keep their
subcomponents in the same folder.

---

## 7. MSW handlers (`mocks/`)

`mocks/handlers.ts` is the **barrel** — it defines the public-facing
domain handlers inline (auth, hospitals, specialties, doctors,
appointments, patient portal, pharmacy, grievance, search, staff auth)
plus co-located seed data, and merges in the split files:
- `mocks/handlers/doctor.ts` (`doctorHandlers`)
- `mocks/handlers/aria.ts` (`ariaHandlers`)
- `mocks/handlers/inventory.ts` (`inventoryHandlers`)
- `mocks/handlers/operations.ts` (`operationsHandlers`) — cohesive
  command-centre demo dataset (three facilities, internally consistent
  numbers) + in-memory alert-lifecycle mutations + jitter

The exported `handlers` array is consumed by `mocks/browser.ts`
(`setupWorker`) and `mocks/server.ts` (`setupServer`); `mocks/init.ts`
wires it up. To add a domain, extend `handlers.ts` directly or add a
`handlers/<domain>.ts` split and import it into the barrel.

Toggled via `NEXT_PUBLIC_USE_MSW=true` — `dev:mock` script.

Use for:
- Demoing the doctor portal AI canvas without a running backend
- Frontend unit/manual tests against deterministic fixtures
- Iterating on UI before the backend endpoint exists (and `dev:mock` demos of
  live portals — e.g. the nurse portal MSW handlers mirror `/api/nurse/*`)

---

## 8. Doctor portal — feature map

The largest feature set. Lives in `app/(doctor)/doctor/*` +
`components/doctor/*`. Major pieces:

| Feature | Page | Components |
|---|---|---|
| Dashboard         | `/doctor/dashboard`         | KPI cards, today's queue glance, pending notes; `DoctorFeedbackCards` (feedback P4 — ops-flag form + patient-feedback digest with case-mix caveat, `feedbackDoctorApi`) |
| OPD Queue (legacy)| `/doctor/queue`             | `QueueBoard`, `QueuePatientCard`, `StatusDropdown`, `EmergencyInsertModal` |
| Live OPD Queue    | `/doctor/queue/today`       | M19.9-P2C — token board: capacity stepper, Now-serving panel (Call Next / Complete / Skip), waiting list w/ live ETAs, walk-in dialog (`doctorQueueApi`) |
| Patient Canvas    | `/doctor/patients/[id]`     | `PatientBanner`, `CanvasTabs`, `VitalsTable`, `MedicationsList`, `VisitHistory`, sticky `AICopilotSidebar` |
| SOAP Notes        | (within canvas)             | `SOAPEditor` with 3 modes: manual / `VoiceDictation` / `AISOAPStream` → wrapped in `AIOutputReview` |
| Prescriptions     | `/doctor/prescriptions/*`   | `PrescriptionBuilder`, `DrugSearchInput`, `DrugRow`, `InteractionResultCard`, `PrescriptionPDFButton` |
| IPD               | `/doctor/ipd/[admissionId]` | `IPDPatientList`, `IPDCanvas`, `DischargePanel` (AI-generated discharge summary HITL) |
| Schedule          | `/doctor/schedule`          | Two tabs (M19.9): **Week View** (`SlotGrid`, `WeekStrip`, `ScheduleStats`, `BlockTimeModal`, `BookedListPanel`) — **availability-driven + OPD/Teleconsult-separated** (M19.9-FIX): mirrors the rules from My Availability, OPD windows show capacity/tokens, Teleconsult windows show the block/unblock slot grid + **My Availability** (`AvailabilityEditor` — weekly OPD/Teleconsult window editor, `availabilityApi`) |

AI flows always go through `AIOutputReview` — no AI mutation
auto-saves. See `app/(doctor)/CLAUDE.md`.

---

## 9. Patient portal — feature map

| Feature | Page | API |
|---|---|---|
| Dashboard       | `/portal`               | `portalApi.dashboard`; `FeedbackInviteCard` (feedback P1 — self-hiding pending-survey banner, caregiver-keyed, `feedbackPortalApi`) |
| Vitals          | `/portal/vitals`        | `portalApi.vitals` + `VitalsTrendChart` |
| Medications     | `/portal/medications`   | `portalApi.medications` |
| Prescriptions   | `/portal/prescriptions` | `patientPrescriptionsApi.list` / `.detail` / `.requestRefill` |
| Lab Reports     | `/portal/reports`       | `labReportsApi.list` / `.detail` / `.trending` |
| Appointments    | `/portal/appointments`  | `appointmentsApi.list` / `.cancel`; `new/page.tsx` books **OPD tokens** (reuses `OpdBookingPanel`) + Teleconsult slots, caregiver-aware (M19.9-FIX6); OPD rows show token # + estimated-arrival strip (M19.9-P2B) |
| Live tracker    | `/portal/appointments/[id]` | M19.9-P2D — `appointmentsApi.tracker` + session SSE (`EventSource`): your-token vs now-serving, position, ETA + arrival window, status banner |
| Billing         | `/portal/billing`       | `billingApi.list` / `.summary` / `.detail` |
| Notifications   | `/portal/notifications` | `notificationsApi.*` |
| Profile         | `/portal/profile`       | `portalApi.updateProfile` (incl. DPDP consent flips) |
| Caregiver mgmt  | `/portal/caregiver/dependents/*` | `caregiverApi.*` |
| Pharmacy order  | `/portal/pharmacy-orders/[id]` | `pharmacyMvpApi.patientTracking` — 5-step stepper + token + invoice when ready, ETA when in-flight, 5-s polling |
| Register        | `/portal/register`      | `patientAuthApi.register` (address + 3 consents) |

Page-specific conventions (cache keys, paging, hero usage): see
`app/(portal)/CLAUDE.md`.

---

## 10. Public site — page map

| Page | API |
|---|---|
| `/home`                   | `specialtiesApi.list` + `hospitalsApi.list` + `doctorsApi.list` |
| `/specialties`            | `specialtiesApi.list` |
| `/hospitals` / `[slug]`   | `hospitalsApi.list` / `.detail` |
| `/doctors` / `[id]`       | `doctorsApi.list` / `.detail` (with filters); `[id]` booking has **In-person (OPD) / Teleconsult** tabs — OPD = `OpdBookingPanel` (`sessionsApi` + `appointmentsApi.bookOpdToken`, M19.9-P2B), Teleconsult = slot picker |
| `/appointments`           | `appointmentsApi.book` (guest patient creation flow) |
| `/grievance`              | `grievanceApi.submit` |
| `/feedback/[token]`       | `feedbackPublicApi.getSurvey` / `.submit` — tokenised one-question-per-screen survey wizard (feedback P1/P2): emoji likert, NPS chips, adaptive drill-downs, DPDP consent capture, bilingual; no auth (single-use token) |
| `/staff-login`            | `staffAuthApi.login` |

Aria chatbot widget is mounted at the `(public)/layout.tsx` level —
available on every public page.

---

## 11. Admin / staff portals — page map

| Page | Role guard | Status |
|---|---|---|
| `/operations`              | `<AdminGuard allow={["admin"]}>` — Command Centre home: network band, KPI band, census/occupancy trends, flow funnel, dept heat, IPD capacity, service-line + finance tiles, top-alerts preview | ✅ Live (Jul 2026 redesign) |
| `/operations/alerts`       | `<AdminGuard allow={["admin"]}>` — Alert Action Centre: lifecycle (new→acknowledged→resolved), assignment, severity filters, resolved history, HITL-gated AI recommendations | ✅ Live |
| `/operations/flow`         | `<AdminGuard allow={["admin"]}>` — ward bed board, evening capacity forecast, ED snapshot + triage mix, OT utilisation | ✅ Live |
| `/pharmacy`                | `<AdminGuard allow={["pharmacist","admin"]}>` — 4 tabs: Live Queue / Inventory / Refills (legacy) / Legacy Queue | ✅ Live |
| `/pharmacy/dispense/[id]`  | `<AdminGuard allow={["pharmacist","admin"]}>` — 3-panel guided dispense | ✅ Live |
| `/pharmacy/counter-display`| **No guard** — public TV display, 3-s polling, flash-on-change | ✅ Live |
| `/pharmacy/audit`          | `<AdminGuard allow={["admin","pharmacist"]}>` — filter bar + paginated audit log | ✅ Live |
| `/portal/pharmacy-orders/[id]` | Patient JWT — 5-step tracking, token, invoice | ✅ Live |
| `/nurse`                   | `<AdminGuard allow={["nurse"]}>` — 5 tabs: Ward Board (NEWS2 bed cards + escalations strip) / Tasks / Vitals Log / Meds (MAR, 5-rights) / Handover (SBAR + AI draft); per-patient Vitals · Chart (care-plan + I/O) · Escalate modals. `nurseApi` → `/api/nurse/*` + `/api/ipd/*` | ✅ Live (IPD P0–P4) |
| `/admin/grievances`        | `<AdminGuard allow={["admin"]}>` | ✅ Live |
| `/admin/feedback`          | `<AdminGuard allow={["admin"]}>` — feedback builder, 7 tabs: questions / templates (i18n publish gate) / trigger rules / invitations / service graph / pulse & scorecards (k-anon) / 360 reviews (HITL synthesis). `feedbackApi` + `feedbackGraphApi` + `feedback360Api` | ✅ Live (feedback P0–P4) |
| `/analytics/experience`    | `<AdminGuard allow={["leadership_analytics","admin"]}>` — XM command centre: KPI tiles, engagement×experience department matrix (k-anon badges), negative themes, recovery queue w/ SLA flags. `feedbackXmApi` | ✅ Live (feedback P5) |
| `/hr/credentialing`        | `<AdminGuard allow={["hr_manager","admin"]}>` — 3 tabs: dossiers (verify/reject) / privilege requests (grant/deny/revoke) / catalogue. `credentialingApi` | ✅ Live (HR P3.S1) |
| `/hr/rostering`            | `<AdminGuard allow={["hr_manager","admin"]}>` — ward × date skill-mix safety board (safe/understaffed/unsafe). `rosteringApi` | ✅ Live (HR P3.S2) |
| `/hr/duty`                 | `<AdminGuard allow={["hr_manager","admin"]}>` — 2 tabs: on-call rota / CME credit tracker (eligible · shortfall). `dutyApi` | ✅ Live (HR P3.S3) |
| `/hr/locum`                | `<AdminGuard allow={["hr_manager","admin"]}>` — locum engagements (activate/complete/cancel) + expandable sessions panel (log + pay). `locumApi` | ✅ Live (HR P3.S4) |
| `/hr/recruitment`          | `<AdminGuard allow={["hr_manager","admin"]}>` — requisitions + candidates; **AI résumé parse** (HITL). `recruitmentApi` | ✅ Live (HR Phase 2) |
| `/hr/payroll/anomalies`    | `<AdminGuard allow={["payroll_admin","finance","admin"]}>` — anomaly scan + acknowledge/dismiss (HITL). `payrollAnomalyApi` | ✅ Live (HR Phase 2) |
| `/hr/performance`          | `<AdminGuard allow={["hr_manager","admin"]}>` — cycles → appraisals → manager review w/ **AI summary HITL**. `performanceApi` | ✅ Live (HR Phase 2 — PMS) |
| `/hr/training`             | `<AdminGuard allow={["hr_manager","admin"]}>` — catalogue / sessions / roster (nominate + complete). `trainingApi` | ✅ Live (HR Phase 2 — L&D) |
| `/hr/onboarding`           | `<AdminGuard allow={["hr_manager","admin"]}>` — checklist + doc-verification gate → creates Employee. `onboardingApi` | ✅ Live (HR Phase 2) |
| `/hr/reimbursements`       | `<AdminGuard allow={["hr_manager","payroll_admin","finance","admin"]}>` — approve(full/reduced)/reject/pay (paise). `reimbursementApi` | ✅ Live (HR Phase 2) |
| `/hr/loans`                | `<AdminGuard allow={["hr_manager","payroll_admin","finance","admin"]}>` — approve(EMI)/disburse(schedule)/repay (paise). `loanApi` | ✅ Live (HR Phase 2) |
| `/hr/exits`                | `<AdminGuard allow={["hr_manager","payroll_admin","finance","admin"]}>` — clearance + **auto-FnF** → marks Employee exited. `exitApi` | ✅ Live (HR Phase 2 capstone) |
| `/hr/attrition`            | `<AdminGuard allow={["hr_manager","admin"]}>` — flight-risk scan + briefing + **AI retention action HITL**. `attritionApi` | ✅ Live (HR Phase 2) |
| `/staff-portal`            | (any staff role) | ✅ Live — card grid linking to each portal |
| `/staff/profile`           | (any staff role) | ✅ Live — read-only identity + change-password form. Linked from the `StaffUserMenu` dropdown in `PortalLogoBar`. |

**Employee Self-Service (ESS)** — the `(employee)/employee/*` route group
(shell `<EmployeeGuard>` + sidebar) is inventoried in
[`app/(employee)/CLAUDE.md`](./app/(employee)/CLAUDE.md). Live ESS pages:
`/employee/{dashboard,profile,attendance,leave,payslips,credentials,performance,
training,reimbursements,loans}` — the last four are HR Phase 2.

> `StaffRole` (`lib/store.ts`) still types `"admin" | "doctor" | "pharmacist" | "nurse"`.
> Backend seed already mints `senior_pharmacist` + `inventory_manager`
> accounts; the frontend enum needs updating before role-aware UI
> (senior approval inbox) lands. Tracked in [`docs/changelog.md`](../docs/changelog.md)
> Outstanding.

---

## 11.5 Front Desk portal — page map (M19.10)

Route group `(frontdesk)`. One `FrontDeskGuard` (roles `front_desk` /
`admin`) from the group layout — never add a second guard. Hospital scope
comes from `FrontDeskHospitalProvider` (`lib/frontdesk/hospital-context.tsx`),
not a global Zustand slice. No clinical data (no SOAP / Rx / labs).

| Page | Path | API |
|---|---|---|
| Dashboard      | `/frontdesk`          | `frontDeskApi.today` |
| Patients       | `/frontdesk/patients` | `frontDeskApi.{searchPatients,roster,registerPatient}` (no-OTP register) |
| Booking        | `/frontdesk/book`     | `frontDeskApi.{bookOpd,bookSlot}` + `doctorsApi` + `sessionsApi` (`is_walk_in` override → `overlap_warning`) |
| Check-in       | `/frontdesk/checkin`  | `frontDeskApi.{checkinBoard,checkIn}` (idempotent) |
| Billing        | `/frontdesk/billing`  | `frontDeskApi.{billingBoard,collectFee,getInvoice}` (idempotent consult-fee invoice) |
| Enquiry        | `/frontdesk/enquiry`  | `doctorsApi` + `sessionsApi` |

i18n under `t.frontDesk.*`. Page-specific rules: `app/(frontdesk)/CLAUDE.md`.

---

## 11.6 Lab & Pathology portal — page map (L1–L3)

Route group `(lab)`. Shell (`lab/layout.tsx`) wraps every page in
`<AdminGuard allow={["admin"]} portal="lab">`; the public status board sits
outside the guard. Dedicated lab roles (lab_tech / phlebotomist /
pathologist) are a later auth slice — backend uses `get_optional_user`.
All calls go through `labApi`; badge variants via `lib/lab/labStatus.ts`.

| Page | Path | Phase |
|---|---|---|
| Worklist            | `/lab`                        | L1 |
| Sample collection   | `/lab/collection/[orderId]`   | L1 (+ home-collection / send-out L3-C) |
| Accession           | `/lab/accession`              | L1 |
| Result entry        | `/lab/result-entry/[itemId]`  | L1 |
| Validation / sign-out | `/lab/validate/[reportId]`  | L1–L2 (HITL release; AI interpret L2) |
| Validation queue    | `/lab/validations`            | L1 |
| QC                  | `/lab/qc`                     | L3-A (Levey-Jennings + Westgard) |
| Reagents            | `/lab/reagents`               | L3-B (lot traceability + alerts) |
| Home collections    | `/lab/home-collections`       | L3-C (phlebotomy worklist) |
| NABL report print   | `/lab/report/[reportId]`      | L3-D |
| Histopathology      | `/lab/histopath`              | L3-E (anatomic pathology / cytology) |
| Audit               | `/lab/audit`                  | L1 |
| Public status board | `/lab-display`                | L2-D (no guard) |

Patient-facing tracker: `components/patient/LabTracker.tsx` (mounted on
`/portal/reports`). HITL gate: results never auto-release — only via the
validation canvas. Worklist + sign-out queue poll at 5 s. i18n under
`t.lab.*`. Page-specific rules: `app/(lab)/CLAUDE.md`.

---

## 11.7 Blood Bank portal — page map (Phases 0–3b)

Route group `(blood-bank)` (rose accent). Shell wraps every page in
`<AdminGuard allow={["admin","blood_bank_technician","blood_bank_officer"]}
portal="blood-bank">`. All calls go through `bloodBankApi`; badge variants via
`lib/blood-bank/bloodBankStatus.ts`. i18n under `t.bloodBank.*`.

| Page | Path | Phase |
|---|---|---|
| Dashboard (KPIs + stock grid)        | `/blood-bank`                          | P1 |
| Donor registry + register            | `/blood-bank/donors`                   | P1 |
| Donor detail (eligibility / defer)   | `/blood-bank/donors/[donorId]`         | P1 |
| Donations worklist + record          | `/blood-bank/donations`                | P1 |
| Donation detail (separate + screen)  | `/blood-bank/donations/[donationId]`   | P1 |
| Screening review (officer HITL)      | `/blood-bank/screening`                | P1 |
| Requests worklist + raise            | `/blood-bank/requests`                 | P2 |
| Request workspace (reserve→crossmatch→issue→transfuse) | `/blood-bank/requests/[requestId]` | P2 |
| Camps (drives + collection vs target)| `/blood-bank/camps`                    | P3b |
| Inventory (FEFO + discard)           | `/blood-bank/inventory`                | P1 |
| Analytics + alerts + CSV exports     | `/blood-bank/analytics`                | P3 |
| Public availability widget           | `(public)/blood-availability`          | P3b (no guard) |
| Patient donor card + request tracking| `(portal)/portal/blood`                | P3b (patient JWT, caregiver-aware) |

HITL gates: units never auto-release — screening release + crossmatch sign-off
are officer-only; a reactive marker / incompatible crossmatch disables Accept.
Worklists + screening + request workspace poll at 5 s; inventory 15 s. The
record-donation form picks the recipient via `frontDeskApi.searchPatients`.

---

## 11.8 Inventory portal — page map (Phases 1–6)

Route group `(admin)/inventory`. Every page wraps `<AdminGuard
allow={["inventory_manager","store_keeper","procurement_officer","admin"]}
portal="inventory">`. All calls go through `inventoryPortalApi`; query keys are
`["inventory", <resource>, ...]` (one `invalidateQueries({ queryKey:
["inventory"] })` refreshes the portal). i18n under `t.inventory.*`. Money is
integer **paise** → `formatINR`. General (non-drug) supplies only — drug stock
stays in the Pharmacy portal.

| Page | Path | Phase |
|---|---|---|
| Dashboard (KPIs + at-risk zone)      | `/inventory`                  | P1 |
| Item master + create                 | `/inventory/items`            | P1 |
| Vendors + create                     | `/inventory/vendors`          | P2 |
| Goods receipt (GS1 scan-to-fill GRN) | `/inventory/receive`          | P2 |
| Indents (raise/approve/issue)        | `/inventory/indents`          | P3 |
| Cycle counts + detail                | `/inventory/counts` · `/counts/[id]` | P3 |
| Requisitions (approve → convert)     | `/inventory/requisitions`     | P4 |
| Purchase orders (+ reorder suggest)  | `/inventory/purchase-orders`  | P4 |
| Vendor returns                       | `/inventory/returns`          | P4 |
| Expiry report (tiered)               | `/inventory/expiry`           | P5 |
| Recalls (raise + batch trace)        | `/inventory/recalls`          | P5 |
| Cold chain (excursion register)      | `/inventory/cold-chain`       | P5 |
| Controlled register                  | `/inventory/controlled`       | P5 |
| Analytics + CSV exports              | `/inventory/analytics`        | P6 |
| AI demand forecasts (HITL)           | `/inventory/forecasts`        | P6 |

HITL: demand forecasts are suggestions — Accept raises a *draft* requisition,
nothing auto-orders. Separation of duties on indent / PO / requisition approval
(approver ≠ raiser → 403). Dashboard summary + alerts poll at 60 s; CSV reports
download via direct `inventoryPortalApi.{valuation,expiry}CsvUrl` links.

---

## 11.9 Aria-Voice Command Centre — page map (Phases 2–3)

Route group `(command-centre)` (light theme, aligned with the other staff
portals — shared `PortalLogoBar` chrome, identical to `(admin)/layout.tsx`)
→ single tabbed page `/command-centre`, wrapped `<AdminGuard
allow={["command_centre","admin"]} portal="command-centre">`. All calls go
through `voiceApi`; hooks in `lib/hooks/useVoice.ts` (`["voice", …]` keys,
15–20 s poll). i18n under `t.commandCentre.*` (en + hi parity). **Real data
only — no mocks.** Reuses `StatCard`, the hand-built SVG charts, `DataTable`,
`Dialog`, `Select` from the analytics suite.

| Tab | What | Data |
|---|---|---|
| Overview     | KPIs (total · resolution rate · AHT · active) + volume area chart, language donut, peak-hours histogram, intent/sentiment panels | `voiceApi.overview(windowDays)` |
| Live Calls   | Active-call cards + live transcript built turn-by-turn | SSE `EventSource(voiceApi.liveStreamUrl(token))` + `liveSnapshot` |
| Call History | Server-filtered table (status/outcome/language) + per-call drill-down dialog (transcript + analytics + consent) | `voiceApi.calls` / `voiceApi.call(id)` |
| Agent Health | Sarvam/Exotel/local telemetry + derived alerts | `voiceApi.health` |

Intent/sentiment panels + the drill-down's analytics section populate once the
Phase-3 pipeline marks a call `done`. Discoverability: reachable at
`/command-centre` (a `staff-portal` hub card is a tracked follow-up). Backend
design: `backend/ARCHITECTURE.md §16`.

---

## 12. Conventions reused across portals

### Empty states
Use `<PortalEmptyState icon={Icon} title="..." description="..." action={{label,href,icon}} />`
from `components/patient/PortalEmptyState.tsx`. Consistent shape across
prescriptions / reports / billing / notifications.

### Page headers
`<PortalPageHero title=".." subtitle=".." live actions={...} />` —
gradient hero with optional live-indicator dot + custom CTA slot.

### Toasts
`useToast()` hook → `toast({ title, description, variant })`.
Variants: `default`, `destructive`, `success`, `warning`.

### Print
Use `print:hidden` Tailwind utility on chrome elements + global
`@media print` rules in `app/globals.css`. Print buttons call
`window.print()` directly.

---

## 12.5 Pharmacy MVP — frontend map

The pharmacy MVP spans **3 portals** with different chrome:

| Surface | Path | Polling | Auth | Notes |
|---|---|---|---|---|
| Staff main page (4 tabs) | `/pharmacy` | 30 s (KPIs) · per-tab below | `AdminGuard["pharmacist","admin"]` | "Live Queue" tab is the default — drops the legacy refill view in front of pharmacists who haven't migrated their muscle memory yet |
| Lane queue (tab content) | `LaneQueueBoard` inside `/pharmacy` | 5 s | (same) | P1/P2/P3 columns with SLA progress bars, emergency banner, WebAudio beep on new emergencies |
| Inventory dashboard (tab content) | `InventoryDashboard` inside `/pharmacy` | 60 s | (same) | 5 KPI cards + alert feed (Raise PR button) + searchable stock table |
| Guided dispense | `/pharmacy/dispense/[id]` | on-demand | (same) | 3-panel: header / scan / checklist. Auto-picks the order if status ∈ {pending, queued, validated, flagged}. SubstitutionPanel inlines when `!batch_id` |
| Counter display | `/pharmacy/counter-display` | 3 s | **public** | Dark gradient TV layout, flash-on-change, live clock. Designed for full-screen unattended display |
| Audit viewer | `/pharmacy/audit` | 30 s | `AdminGuard["admin","pharmacist"]` | Filter bar (user / entity / action prefix), paginated table, expandable JSON metadata cells |
| Patient tracking | `/portal/pharmacy-orders/[id]` | 5 s | Patient JWT | 5-step horizontal stepper. Token + counter card when ready, ETA countdown when in-flight |

### Pharmacy-only conventions

- **Money** — backend gives integer paise; render with `formatRupees(paise)` (`paise / 100` with 2-decimal locale formatting). Never `Number(x).toFixed(2)` directly on a paise value.
- **WebAudio beep** — `LaneQueueBoard.playEmergencyBeep()` synthesises a two-tone sine sweep, gated by `prefers-reduced-motion`. Tracks new emergency IDs via `useRef<Set<string>>` so the same order doesn't beep twice during polling.
- **Cache keys** — `["pharmacy-mvp", "queue", "lanes"]`, `["pharmacy-mvp", "order", id]`, `["pharmacy-mvp", "inventory", "summary", hospitalId]`, etc. Always namespace with `"pharmacy-mvp"` so legacy `["pharmacy-queue"]` keys can coexist.
- **i18n** — every string lives under `t.pharmacyMvp.*` in both `en.ts` and `hi.ts`. Sub-namespaces: `lanes`, `dispense`, `tracking`, `validation`, `emergency`, `inventory`, `substitution`, `counterDisplay`, `audit`.
- **TanStack Query v5** — no `onSuccess`/`onError` on `useQuery` (removed in v5). Use `useEffect(() => …, [data])` patterns or move side effects to `useMutation` (still supports both).

---

## 13. Adding a new portal (the future-portals list)

For each upcoming portal (`employee`, `inventory`, `super-admin` —
`front-desk` and `lab` already shipped this way):

1. Run `/new-portal <name>` — bootstraps the folder + chrome +
   `CLAUDE.md`.
2. Add the role to `StaffRole` in `lib/store.ts`.
3. Add a `PORTAL_ROLES.<name>` entry in `app/(public)/staff-login/page.tsx`.
4. Add a card to `app/(admin)/staff-portal/page.tsx`.
5. Add MSW handlers to the `mocks/handlers.ts` barrel (inline, or a `mocks/handlers/<name>.ts` split imported there) if backend isn't ready.
6. Backend: add `routers/<name>.py` + `services/<name>_service.py` once
   the surface is settled — run `/add-endpoint <name>` to scaffold.

---

## 14. TypeScript notes

- `tsconfig.json` `strict: true`. Implicit-any is an error.
- Component prop types live in the same file as the component (no
  separate `types.ts` per component).
- API types are NOT split — they all live in `lib/api.ts` so MSW
  handlers + UI use the same interfaces and contract drift = TS error.
- `useQuery({ queryFn })` infers data type — let it; don't annotate
  unless TS gets confused.
- `tsconfig.json` is **rewritten by Next on every `next dev` / `next build`**
  (it normalises `jsx` and appends `.next/dev/types/**/*.ts` to `include`).
  Expect incidental churn there; don't fight it.

---

## 15. Build toolchain (Next 16 · React 19 · Turbopack)

Upgraded from Next 14.2.4 / React 18 on 2026-07-31. Pinned in
`package.json`: `next@16.2.12`, `react`/`react-dom@19.2.8`,
`eslint-config-next@16.2.12`, `eslint@9`.

| Concern | State |
|---|---|
| Bundler | **Turbopack — the default** for `next dev` and `next build`. No custom webpack config exists; if one is ever added, `next build` fails unless it also passes `--webpack`. |
| Dev output dir | `.next/dev` (separate from `next build`), so dev + build can run concurrently. |
| Node | **≥ 20.9 required.** `frontend/Dockerfile` and CI both pin Node 22. |
| Lint | `next lint` was **removed** in Next 16 and `next build` no longer lints. `npm run lint` calls the ESLint CLI directly against `eslint.config.mjs` (flat config). |
| Production output | `output: "standalone"` — unchanged, verified working under Turbopack. |

### Traps this upgrade exposed

- **`@import` must be the first rule in `globals.css`** — above the
  `@tailwind` directives. Tailwind expands `@tailwind base` into thousands
  of lines, so an `@import` written after it lands mid-file and Turbopack
  rejects it (webpack silently tolerated it, but the resulting CSS was
  invalid and the font never applied). This is why the Google Fonts import
  sits at line 1.
- **Every `page.tsx` needs a default export.** A stub that existed only to
  placate a route-group directory (`app/(public)/page.tsx`, `export {}`)
  now fails route typegen — `/` is served by `app/page.tsx` alone.
- **`data-scroll-behavior="smooth"` on `<html>`** (`app/layout.tsx`) is
  required to keep instant scroll-to-top on navigation, because
  `globals.css` sets `html { scroll-behavior: smooth }`. Without the
  attribute Next 16 stops overriding it and route changes smooth-scroll.
- **React 19 types `useRef<T>(null)` as `RefObject<T | null>`.** Helpers
  that accept a ref must widen their parameter (see `useInViewOnce` in
  `app/(public)/home/page.tsx`).

Request-time APIs (`cookies`, `headers`, `params`, `searchParams`) became
async in Next 15 and sync access was removed in 16 — **this app is
unaffected**: it has no `next/headers` usage, no middleware, no route
handlers, and every dynamic-segment page is a Client Component reading
`useParams()`.
