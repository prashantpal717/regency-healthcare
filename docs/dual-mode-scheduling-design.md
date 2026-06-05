# Dual-Mode Healthcare Scheduling — Design Doc

> **Status:** Design locked, awaiting implementation green-light.
> **Tracking:** [`docs/changelog.md`](./changelog.md) (M19.9-P2).
> **Locked decisions** (from the May 30 design questionnaire): per-time-block
> OPD/Teleconsult, sensitive-fields-only approval, block-removal-if-bookings,
> Slot=Teleconsult-only with new OpdSession table, walk-ins to end of queue,
> no-shows skip cleanly, multiple sessions per day with distinct token
> sequences.

> ## ⭐ INVARIANT — Doctor-controlled OPD capacity
>
> **The doctor decides how many patients they will screen in an OPD session.
> That number (`max_capacity`) is the SINGLE source of truth for how many
> tokens can ever be issued for that session.**
>
> - The doctor sets `max_capacity` when configuring the OPD window (Module A).
>   No system-imposed default; the doctor's number wins.
> - Patients can book tokens **only up to** `max_capacity`. Token #1 …
>   Token #`max_capacity`. There is no token #(`max_capacity` + 1) via the
>   normal booking path.
> - The booking transaction enforces this atomically:
>   `tokens_issued < max_capacity` is checked under a row lock before the
>   counter is incremented; when full, booking returns **409 "Session full"**.
> - **Walk-ins** (front-desk-issued) are the ONLY way a token beyond
>   `max_capacity` can exist — and even then, the front desk is making a
>   conscious override that the doctor's UI surfaces ("3 walk-ins added
>   beyond your cap of 30"). Online/Aria booking can never exceed the cap.
> - The doctor can **raise or lower** `max_capacity` mid-session (Module E,
>   §6) — lowering is rejected below `tokens_issued` (can't un-issue tokens);
>   raising immediately re-opens booking. The cap is always the doctor's call.
>
> Every implementer of P2A/P2B MUST treat `max_capacity` as the doctor's
> binding decision. Do not auto-compute capacity from session length / slot
> math — OPD has no slot math by design.

---

## 1. Goals & non-goals

### Goals
- **Strict mode isolation** per doctor: OPD = predictive token queue (no fixed
  slot times), Teleconsult = fixed-length slots (15 min default).
- **Doctor self-service availability editor** with per-time-block OPD vs
  Teleconsult, capacity caps, non-overlap validation.
- **Token-based OPD booking** with dynamic ETA computed from the doctor's
  rolling average consultation time.
- **Real-time queue tracker** for patients (SSE) so the waiting area doesn't
  overflow.
- **Doctor queue orchestrator** ("Call Next" / "Complete") that drives the
  state machine and triggers analytics + ETA recompute.
- **Background analytics loop** that updates `avg_consultation_time` per
  completion and pushes updated ETAs to every connected tracker client.

### Non-goals (for this iteration)
- Approval workflow on availability edits — that's the existing M19.9-P3
  plan, layered on top of this.
- Facility-admin role + portal — that's M19.9-P4.
- Doctor running-late / pause-queue button — covered in §7 edge cases as a
  follow-up.
- Insurance / TPA integration on bookings.
- Doctor-side multi-region (DST) — IST only.

---

## 2. Data model (additions + changes)

### New tables

#### `doctor_availability`
Recurring weekly template per doctor. One row per (doctor, weekday, mode,
time-block). Non-overlap enforced at the service layer (one row's
`[start_time, end_time)` cannot overlap another row's window for the
same doctor on the same weekday — *across modes*).

```sql
id                       UUID PK
doctor_id                UUID FK doctors.id  NOT NULL  (indexed)
weekday                  SMALLINT NOT NULL          -- 0=Mon … 6=Sun
mode                     ENUM('OPD','TELECONSULT')  NOT NULL
start_time               TIME NOT NULL
end_time                 TIME NOT NULL              -- > start_time
slot_duration_minutes    SMALLINT NULL              -- required for TELECONSULT, null for OPD
max_capacity             SMALLINT NULL              -- required for OPD (doctor's chosen patient cap → token count), null for TELECONSULT
is_active                BOOLEAN DEFAULT true
created_at / updated_at  TIMESTAMPTZ
UNIQUE (doctor_id, weekday, start_time)             -- prevents accidental duplicates
```

#### `availability_override`
One-off date-specific overrides (cancel a Wednesday, add a Saturday camp).
Wins over the recurring template for that date.

```sql
id                       UUID PK
doctor_id                UUID FK doctors.id  NOT NULL  (indexed)
override_date            DATE NOT NULL              (indexed)
action                   ENUM('CANCEL_ALL','ADD_WINDOW') NOT NULL
-- if action = ADD_WINDOW, fill these mirror columns:
mode                     ENUM('OPD','TELECONSULT') NULL
start_time               TIME NULL
end_time                 TIME NULL
slot_duration_minutes    SMALLINT NULL
max_capacity             SMALLINT NULL
reason                   VARCHAR(200) NULL
created_at / updated_at  TIMESTAMPTZ
```

#### `opd_session`
Materialised per-date instance of an OPD availability window. Created by a
nightly job (or on-demand on first booking attempt) for every working day in
a 14-day forward window. Holds the running token counter — atomic increments
prevent double-issue under concurrent booking.

```sql
id                       UUID PK
doctor_id                UUID FK doctors.id  NOT NULL  (indexed)
session_date             DATE NOT NULL                 (indexed)
start_time               TIME NOT NULL
end_time                 TIME NOT NULL
max_capacity             SMALLINT NOT NULL
tokens_issued            SMALLINT NOT NULL DEFAULT 0   -- last issued (#N)
tokens_completed         SMALLINT NOT NULL DEFAULT 0   -- monotonic; for analytics
current_serving_token    SMALLINT NULL                 -- the In-Consultation token; null when idle
status                   ENUM('SCHEDULED','ACTIVE','CLOSED') NOT NULL DEFAULT 'SCHEDULED'
session_started_at       TIMESTAMPTZ NULL              -- set when doctor calls 1st token
session_ended_at         TIMESTAMPTZ NULL              -- set when last token completes or doctor closes
created_at / updated_at  TIMESTAMPTZ
UNIQUE (doctor_id, session_date, start_time)
```

#### `doctor_analytics`
One row per doctor. Updated by the analytics worker on every completion.

```sql
doctor_id                UUID PK FK doctors.id
avg_consultation_minutes NUMERIC(5,2) NOT NULL DEFAULT 10.0  -- cold start
sample_size              INTEGER NOT NULL DEFAULT 0           -- completions counted
last_recomputed_at       TIMESTAMPTZ NULL
created_at / updated_at  TIMESTAMPTZ
```

Rolling-average window: **last 50 completed appointments** per doctor (configurable in `config.py`). On the 51st completion, we drop the oldest. Service computes from the `appointments` table on demand — no separate "samples" table.

### Existing tables — changes

#### `slot`
Add a `mode` column. Existing rows backfilled as `TELECONSULT` (since the
spec retires OPD slots; existing seed-data slots represent today's
fixed-time-block OPD which we're reclassifying as Teleconsult for legacy
compatibility). A second pass in the seed script will start producing true
mode-aware slots.

```sql
+ mode  ENUM('OPD','TELECONSULT') NOT NULL DEFAULT 'TELECONSULT'
```

> NOTE: Slot rows with `mode=OPD` are **deprecated** going forward — they
> stay only to keep historical bookings linkable. New OPD bookings go
> through `opd_session` + `appointment.token_number`.

#### `appointment`
Add token semantics for OPD.

```sql
+ session_id              UUID NULL FK opd_session.id    -- mutually exclusive with slot_id (CHECK constraint)
+ token_number            SMALLINT NULL                  -- monotonic within a session, set at booking
+ estimated_visit_time    TIMESTAMPTZ NULL               -- set at booking, recomputed on every queue event
+ actual_start_time       TIMESTAMPTZ NULL               -- "Call Next" click
+ actual_end_time         TIMESTAMPTZ NULL               -- "Complete" click
+ no_show_at              TIMESTAMPTZ NULL               -- "Skip / No-Show" click
+ is_walk_in              BOOLEAN NOT NULL DEFAULT false
```

Extend `AppointmentStatus` enum:
```
+ waiting              -- OPD token issued, not yet called
+ in_consultation     -- doctor clicked "Call Next"
+ no_show             -- doctor clicked "Skip"
```
Existing `confirmed | completed | cancelled` stay for Teleconsult + legacy.

### State machine

```
                       (book token)         (call next)            (complete)
   ─────────► WAITING ─────────────► IN_CONSULTATION ────────► COMPLETED
                  │                             │
                  │ (cancel)                    │ (complete)
                  ▼                             ▼
              CANCELLED                     COMPLETED
                  │
                  │ (admin skip / patient no-show)
                  ▼
              NO_SHOW
```

Teleconsult flow stays `confirmed → completed | cancelled` (unchanged).

---

## 3. API contract

All routes under `/api/doctor/*` are signed-in-doctor only; `/api/patients/me/*`
are caregiver-aware via `X-Acting-For`. New routes ordered by which phase
delivers them.

### Doctor availability (P2A)
- `GET    /api/doctor/me/availability` — list doctor's weekly template + upcoming overrides.
- `POST   /api/doctor/me/availability` — add a new (weekday, mode, window). Validates non-overlap. Body: `{weekday, mode, start_time, end_time, slot_duration_minutes?, max_capacity?}`.
  - **OPD validation:** `mode='OPD'` → `max_capacity` is **required** and `> 0`; `slot_duration_minutes` must be null. The doctor's `max_capacity` is the number of patients they choose to screen → exactly that many bookable tokens. Reject (400) if missing.
  - **Teleconsult validation:** `mode='TELECONSULT'` → `slot_duration_minutes` is required; `max_capacity` must be null (slot count is derived from window ÷ slot_duration).
- `PATCH  /api/doctor/me/availability/{id}` — edit existing row. Same OPD/Teleconsult validation. Lowering `max_capacity` below the count of already-issued tokens in any materialised future session is rejected (409 — can't un-issue tokens).
- `DELETE /api/doctor/me/availability/{id}` — remove. Blocked (409) if any future booking exists on the affected weekday within the materialised window.
- `POST   /api/doctor/me/availability/overrides` — add a date-specific override.
- `DELETE /api/doctor/me/availability/overrides/{id}` — remove override.

### Public booking surface (P2B)
- `GET  /api/doctors/{id}/sessions?from=…&to=…` — list materialised sessions in window. Returns OPD sessions with `(date, start, end, max_capacity, tokens_issued, status)` and Teleconsult slots (existing shape).
- `POST /api/appointments/opd` — book OPD token. Body: `{doctor_id, session_id, patient_name?, patient_phone?, chief_complaint?}`. Returns `{appointment_id, token_number, estimated_visit_time, queue_position}`. Atomic INSERT + token_counter increment in a single transaction (`SELECT … FOR UPDATE` on the session row).
- `POST /api/appointments/teleconsult` — existing slot-based path, renamed for clarity. Body unchanged.

### Live tracker (P2C)
- `GET /api/appointments/{id}/tracker` — one-shot snapshot: `{token_number, current_serving_token, position_in_queue, estimated_visit_time, eta_minutes_remaining, session_status}`. Patient-portal-friendly REST.
- `GET /api/sessions/{id}/stream` — SSE stream of queue updates for that session. Events:
  - `token_called` — `{calling_token, called_at}`
  - `token_completed` — `{completed_token, duration_minutes, new_avg}`
  - `eta_recomputed` — `{token_number, estimated_visit_time}` (multiple events fire on a recompute, one per waiting token)
  - `session_started`, `session_ended`

### Doctor queue orchestrator (P2D)
- `GET   /api/doctor/me/queue/today` — today's active session + waiting list (sorted by token).
- `POST  /api/doctor/me/queue/call-next` — calls next waiting token. Sets `current_serving_token`, `actual_start_time`. Pushes SSE event.
- `POST  /api/doctor/me/queue/complete` — completes current. Sets `actual_end_time`, fires analytics + ETA recompute.
- `POST  /api/doctor/me/queue/skip` — marks current as `no_show`. Doesn't update analytics. Pushes SSE event.
- `POST  /api/doctor/me/queue/walk-in` — front-desk / doctor issues a walk-in token. Same shape as `/appointments/opd` but flags `is_walk_in=true` and goes to end of queue. **This is the only path that may exceed `max_capacity`** — the doctor/front-desk is making a conscious override; the queue UI shows "N walk-ins beyond cap".
- `PATCH /api/doctor/me/queue/session/{id}/capacity` — doctor raises or lowers the live session's `max_capacity` mid-session. **Raising** immediately re-opens online booking (frees `new_cap − tokens_issued` more tokens). **Lowering** is rejected (409) below `tokens_issued` — already-issued tokens are never un-issued. This is how the doctor stays in control of "how many more I'll screen today".

### Analytics (P2E)
- Internal only — no public endpoint. Background recomputation hook fires inside `complete` and `skip` handlers.

---

## 4. Frontend surfaces

### Doctor portal
- **`/doctor/schedule`** — extended with an "Availability" tab. Editor: 7-day grid with OPD/Teleconsult time blocks (drag to size, click to toggle mode). When a block is set to **OPD**, the editor shows a **required "Patients to screen (max tokens)"** number input — this is the doctor's capacity decision and the only thing that determines token count. When set to **Teleconsult**, it shows a "Slot length (min)" input instead (mutually exclusive — never both). Overrides drawer for date-specific changes. Non-overlap validation inline.
- **`/doctor/queue/today`** (new) — replaces the demo `_QUEUE` mock from `doctor_portal.py`. Shows today's session, current-token panel, waiting list, and a **"Tokens: X issued / Y cap"** badge with a quick **+/− capacity stepper** so the doctor can decide on the fly to screen a few more (or stop taking new ones). Three action buttons: **Call Next** / **Complete + Prescription** / **Skip**. The Complete button opens the existing prescription writer modal; on save fires the queue completion + analytics recompute.

### Patient portal
- **`/portal/appointments/[id]`** — live tracker view. SSE-driven. Big token #, "In room: #32", "Your token: #50", "~18 min remaining". Suggested arrival window.
- **`/portal/appointments/new`** — OPD vs Teleconsult selector after picking the doctor. OPD path shows sessions; Teleconsult path shows time-slots.

### Public site
- **`/doctors/[id]`** — booking section restructured: tabs for OPD / Teleconsult based on what the doctor offers. OPD tab shows next 14 days × sessions; Teleconsult shows the existing slot picker.
- **`/appointments`** — guest booking flow updated for both modes.

### Aria voice booking
- New branch after doctor+date selection: prompt "OPD with token or fixed teleconsult slot?". OPD path issues a token instead of slot-picker. Aria reads back estimated arrival window.

---

## 5. ETA + analytics algorithm

### Cold start
- New doctor → `avg_consultation_minutes = 10.0`, `sample_size = 0`.
- Until `sample_size ≥ 5`, use the default rather than the rolling average (avoids wild swings on the first few samples).

### Rolling average
- Window = **last 50 completions** (configurable via `settings.ETA_ROLLING_WINDOW`).
- On every `complete` event:
  ```sql
  SELECT AVG(EXTRACT(EPOCH FROM (actual_end_time - actual_start_time)) / 60.0)
  FROM   appointments
  WHERE  doctor_id = $1
   AND   status = 'completed'
   AND   actual_end_time IS NOT NULL
  ORDER  BY actual_end_time DESC
  LIMIT  50;
  ```
- Persist to `doctor_analytics`.

### ETA per waiting token
```
estimated_visit_time(token N)
  = session.session_started_at OR session.start_time
  + (N - current_serving_token) × doctor.avg_consultation_minutes
```
- If `current_serving_token IS NULL` (session not yet started), use `session.start_time` as the anchor and `(N − 1) × avg_consultation_minutes` as the offset.
- Update is broadcast on:
  - **complete** — anchor shifts to actual completion time, recompute everyone behind.
  - **skip** — same as complete but doesn't count toward avg.
  - **walk-in** — append at `tokens_issued + 1`, push that single token's ETA.

### Background recompute pattern
- Sync, in-request, inside the `complete` / `skip` handlers. We're talking <50 waiting tokens per session — `O(N)` is fine.
- ETA push: one SSE `eta_recomputed` event per waiting token, fanned through a per-session pub/sub channel (Redis if available, else in-process subscriber list — already abstracted via `_MemoryRedis` fallback).

---

## 6. Edge cases & decisions

| Case | Behaviour |
|---|---|
| **Walk-in** | Front desk admin (or doctor) clicks "Walk-in token". Always appended at `tokens_issued + 1`. Patient gets a paper token + (optional) SMS with ETA. No SSE update needed for existing waiting tokens — their position is unchanged. |
| **No-show** | Doctor clicks Skip. Token transitions to `no_show`. Doesn't count toward rolling avg. Everyone behind shifts down by one position; one `eta_recomputed` event per waiting token. |
| **Booking cutoff** | Soft: bookings allowed until `session.tokens_issued >= session.max_capacity`. Hard: bookings closed when `session.status = CLOSED` (doctor manually closes OR session_end + 30 min auto-close). |
| **Capacity exceeded** | The `INSERT … FOR UPDATE` transaction will detect `tokens_issued >= max_capacity` and return `409 Conflict` with a "session full" message. Aria + portal show the next available session. |
| **Doctor running late** | Phase 2 ships without a "pause" button — if the doctor doesn't click Call-Next, ETAs naturally drift (we recompute on every state change, including a periodic 5-min tick if no events for >10 min). A "pause / running late by N min" button lands in a follow-up. |
| **Session start transition** | `SCHEDULED → ACTIVE` on first `call-next`. `ACTIVE → CLOSED` on last token's complete OR on manual close OR on `session_end + 30 min`. |
| **Caregiver booking** | Existing `X-Acting-For` header routes the token under the dependent's `patient_id`. Tracker page reads the dependent's `appointment_id`. No special-casing needed beyond the booking endpoint. |
| **Patient cancels token #N** | Status `cancelled`. Behind-positions shift down — push `eta_recomputed`. Token number is NOT reused. |
| **Session has 0 bookings at end-time** | Auto-close to `CLOSED`, no analytics impact. |

---

## 7. Migration story

### Existing data
- All current `slot` rows backfill to `mode = 'TELECONSULT'`. They keep working — existing bookings continue to link via `appointment.slot_id`.
- All current `appointments` continue to render in patient + doctor portals. They appear under Teleconsult on the new UI.
- `Doctor.available_days` (the JSON list) is **kept** as the source for backfilling `doctor_availability` rows. Migration script reads each doctor's `available_days` and creates a default OPD window for each weekday (9-11 OPD, cap 30, since that's what the demo today implicitly does).
- `Doctor.available_days` becomes **read-only** going forward — derived from `doctor_availability`. Future P2A migration drops it once everything reads from the new table.

### Seed script changes
- New `seed_doctor_availability()` that fans out 245 doctors × ~3 weekdays × 1 OPD window each = ~735 rows.
- New `seed_opd_sessions()` for the next 14 days that materialises sessions from the availability templates.
- `seed_slots()` retired for OPD — only generates Teleconsult slots (1 per doctor per weekday at 4-6 PM, 15-min × 8 = 8 slots).
- `seed_doctor_analytics()` seeds the cold-start row for every doctor.

### Compat shim
- Phase 2 ships the new endpoints alongside the old. Old `/api/appointments` (slot-based) continues to work — gets routed to the Teleconsult code path when the slot's `mode = TELECONSULT`. OPD slots in the existing tables are "frozen" — readable, not bookable.
- The old `Doctor.available_days` continues to feed the public booking flow until the public booking UI is updated in P2B.

---

## 8. Phased rollout

> Each phase is a **separate, mergeable PR**. Each ends with a working app —
> if priorities shift mid-way, we stop after the current phase without
> breaking anything.

### Phase 2A — Availability foundation (~1 week)
- Migration `0013_DUAL_MODE_SCHEDULING` (draft attached) — adds the 4 new tables + Slot.mode + Appointment columns.
- `DoctorAvailability`, `AvailabilityOverride`, `OpdSession`, `DoctorAnalytics` models + Pydantic schemas.
- Service: `doctor_availability_service` (CRUD + non-overlap validation + override resolution).
- Routes: `/api/doctor/me/availability/*`.
- Seed extensions.
- **Frontend**: `/doctor/schedule` "Availability" tab — weekly grid editor.
- Tests: non-overlap validation, override-wins, 7 doctor-portal endpoint tests.

### Phase 2B — OPD token booking (~1 week)
- `OpdSession` materialisation worker (APScheduler nightly + on-demand fallback).
- Service: `opd_booking_service` (token issuance with `SELECT FOR UPDATE`, ETA initial computation).
- Routes: `/api/appointments/opd`, `/api/doctors/{id}/sessions`.
- Public booking UI: doctor-detail page split into OPD / Teleconsult tabs.
- Aria voice flow: branch after doctor pick, OPD path issues token.
- Patient portal: appointments list shows token # + ETA.

### Phase 2C — Doctor queue orchestrator (~1 week)
- Routes: `/api/doctor/me/queue/*` (today, call-next, complete, skip, walk-in).
- Service: `doctor_queue_service` — drives the state machine.
- **Frontend**: `/doctor/queue/today` — replaces `_QUEUE` mock.
- Prescription writer integration on Complete.
- Tests: full state machine + walk-in + skip behaviours.

### Phase 2D — Live tracker (~3-5 days)
- SSE endpoint `/api/sessions/{id}/stream`.
- In-process publisher with Redis fan-out fallback.
- `eta_recomputed` push on completes / skips / walk-ins.
- **Frontend**: `/portal/appointments/[id]` live tracker page.
- 5-minute server-side keepalive recompute (handles "doctor didn't click anything for 10 min").

### Phase 2E — Analytics loop (~3-5 days)
- `DoctorAnalytics` recompute service.
- Cold-start handling (`sample_size < 5` → use default).
- Background hook on `queue/complete` route fires recompute synchronously (it's a 1-query lookup; sub-50 ms).
- SSE push of `eta_recomputed` events.
- Tests: rolling-window math, cold-start, no-show non-counting.

---

## 9. Risks & mitigations

| Risk | Mitigation |
|---|---|
| **SSE connection count scales** with concurrent patient page-views per active session (~50 max). | Each session has at most 50 connections (= max_capacity). Fan-out via in-process pub/sub is fine at this scale; Redis pub/sub when we cross to multi-worker. |
| **Aria voice booking gets complex** with two modes. | OPD path is shorter than Teleconsult (no slot pick). Aria asks `"OPD with token or fixed teleconsult appointment?"` — fall back to OPD if user doesn't understand. |
| **Demo data migration** breaks Aria bookings already in flight. | Compat shim (§7) keeps old endpoints working. Old slot-based path routes Teleconsult by design. |
| **Token concurrency** — two patients click "Book" at the same time. | `SELECT … FOR UPDATE` on `opd_session` row inside the booking transaction. Postgres handles it; SQLite serializes by default. |
| **Walk-in fairness** — patients who booked online see walk-ins jump in. | Walk-ins go to **end** of queue (locked design). Patient ETA only shifts if a no-show frees a slot ahead. |
| **Doctor doesn't click "Complete"** | 5-min keepalive recompute prevents UI staleness. Pause/late-by-N button planned as a Phase 2C+ tweak if needed. |

---

## 10. Open follow-ups (not in scope)

- Approval workflow on availability edits (M19.9 P3).
- Facility admin role + portal (M19.9 P4).
- "Doctor running late by N min" button.
- ICU / ward-round flow (not OPD or Teleconsult).
- Multi-language SMS for token issuance.
- Patient feedback on consultation length (improves analytics signal).
