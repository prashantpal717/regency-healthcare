# Feedback Ecosystem — Complete Journey Runbook

**Audience:** anyone operating or demoing the feedback platform for the
first time — zero prior knowledge assumed.
**What this is:** a click-through of **every feedback journey** in the
system, in the order you'd set them up for real, plus the demo shortcuts,
config knobs, and a "why didn't my survey appear?" troubleshooting table.
**100% local** — SQLite, no cloud. AI features (360 synthesis) run
offline via the deterministic DemoClient when no API key is set.

> Design: [`../feedback-ecosystem-design.md`](../feedback-ecosystem-design.md) ·
> Domain index: [`../domains/feedback.md`](../domains/feedback.md) ·
> Delivered summary: [`../features_delivered.md`](../features_delivered.md) §1.28.

---

## 0. Boot the stack

```bash
# one-time deps
cd backend && pip install -r requirements.txt && cd ..
cd frontend && npm install && cd ..

# migrate (feedback tables land in 0077–0079)
cd backend && alembic upgrade head

# run (two terminals)
cd backend  && uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev
```

Open **http://localhost:3000**. Staff sign-in is at `/staff-login`.

### Sign-ins used in this runbook

| Journey role | How to sign in |
|---|---|
| Admin (builder, XM, grievance queue) | `/staff-login` — `admin` / `admin123` |
| Doctor (completes visits; ops-flags + digest) | `/staff-login` — `drsharma` / `doctor123` |
| Patient (receives + answers surveys) | `/portal/login` — mobile + password → OTP (in `APP_ENV=development` the OTP is printed to backend stdout and echoed in the API response). Register first at `/portal/register` if you have no patient. |
| Employee (ESS: pulse, scorecards, recognition, My 360) | `/staff-login` — `employee@regencyhealth.co.in` / `Employee@4321` (Anita, nurse — seeded by the HR demo; see [`employee-hr-erp-demo-runbook.md`](./employee-hr-erp-demo-runbook.md)) |
| Leadership (XM centre) | `/staff-login` — `leadership@regencyhealth.co.in` / `demo1234` (seeded by `make analytics-mvp`) — or just use `admin` |

---

## 1. The 5-minute mental model

Everything in the ecosystem is one loop, repeated per audience:

```
domain event ──► trigger rule ──► invitation (single-use token)
 (visit done,      (admin-authored:      │
  discharge,        which survey,        ▼
  cycle due)        delay, caps)   respondent answers in the
                                   one-tap wizard /feedback/[token]
                                         │
                                         ▼
                            response + answers (attributed to a
                            department / doctor for analytics)
                                │                    │
                     low score? ▼                    ▼
                    grievance "recovery"      aggregates: builder
                    work item → resolved →    summaries + /analytics/
                    "you said, we did" ping   experience (XM centre)
```

Five surfaces sit on that loop:

| Surface | URL | Who |
|---|---|---|
| **Builder** (author everything) | `/admin/feedback` — 7 tabs | admin |
| **Survey wizard** (answer anything) | `/feedback/[token]` — no login, the token IS the auth | patient / employee (same page) |
| **Patient portal banner** | `/portal` top card | patient |
| **ESS cards** (surveys · recognition · My 360) | `/employee` | employee |
| **Doctor cards** (ops-flag · digest) | `/doctor/dashboard` bottom | doctor |
| **XM command centre** | `/analytics/experience` | leadership / admin |

One background job (`feedback_lifecycle`, every 30 min) does the
housekeeping: reminders/expiry, employee cycles, implicit-signal
ingestion. §10 shows how to force it immediately for demos.

---

## 2. Journey 0 — author your first survey (do this once, first)

Nothing fires until an admin publishes a template and wires a rule.
Sign in as **admin** → **`/admin/feedback`**.

1. **Questions tab** — create the bank items (code · English · Hindi ·
   scale). For a first patient survey make two:
   - `overall_experience` · "How would you rate your overall experience?"
     / "आप अपने समग्र अनुभव को कैसे आंकेंगे?" · scale `likert5`
   - `recommend` · "How likely are you to recommend us to family or
     friends?" / "आप हमें परिवार या मित्रों को सुझाने की कितनी संभावना
     रखते हैं?" · scale `nps`

   Scales: `likert5` (emoji 1–5) · `nps` (0–10 chips) · `yes_no` ·
   `text` (comment box) · `tags` (tap-chips).

2. **Templates tab** — create `post_visit` · name en+hi · instrument
   **micro** → attach both questions (leave *Module* blank — blank =
   always shown) → **Publish**.

   > **Try it:** create a question with no Hindi text and publish — the
   > gate refuses with a 422 naming the offending question code. That's
   > the i18n-parity gate; nothing ships half-translated.

3. **Trigger Rules tab** — name "Post appointment", event
   **Appointment completed**, template `post_visit`, delay `0` min (prod
   would use 120), cap 7 days → create. Only published templates are
   offered.

That's the entire authoring loop. Every other journey below reuses it
with a different instrument/event.

---

## 3. Journey 1 — patient post-appointment (the flagship)

**Cast: one patient + one doctor.**

1. As **patient**: book a visit with Dr. Sharma (`/portal/appointments/new`,
   or publicly at `/doctors`).
2. As **doctor** (`drsharma`): open **`/doctor/queue`**, find the
   appointment, set its status to **DONE**. (The live OPD token queue's
   **Complete** button at `/doctor/queue/today` fires the same hook.)
3. As **patient**: reload `/portal` — a **"How was your visit?"** banner
   is now at the top (with your 0-min delay; a real 2 h delay keeps it
   hidden until then). Click **Give feedback**.
4. The wizard: consent checkbox → Start → tap an emoji → auto-advances →
   tap an NPS number → auto-submits → animated thank-you. Give **good**
   scores this first time (4–5 and 9–10). Toggle the language switch in
   the navbar mid-survey — questions flip to Hindi.
5. Re-open the survey link → friendly "no longer active" screen. Tokens
   are single-use.

**Demo shortcut (no doctor needed):** the builder's manual event-fire —
```bash
TOKEN=$(curl -s -X POST localhost:8000/api/auth/staff/login \
  -H 'content-type: application/json' \
  -d '{"username":"admin","password":"admin123"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

curl -s -X POST localhost:8000/api/feedback/admin/events \
  -H "authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -d '{"event_type":"appointment_completed","respondent_type":"patient","patient_id":"<PATIENT_UUID>"}'
```
The response contains the invitation's `token` — open
`http://localhost:3000/feedback/<token>` directly.

---

## 4. Journey 2 — detractor → recovery → "you said, we did"

Same setup as Journey 1, but answer **badly** (a 1–2 emoji, NPS ≤ 6):

1. Submit the low-scoring survey (needs a *second* appointment or the
   manual fire above — the fatigue governor blocks a second survey to
   the same patient within `FEEDBACK_GLOBAL_CAP_DAYS`; for demos set it
   to `0` in `backend/.env` or use a different patient).
2. As **admin**: open **`/admin/grievances`** — a new ticket
   **"Service recovery: Post-visit survey"** is there, description
   listing the low scores. It was created in the same transaction as the
   submission; the signal cannot be lost.
3. Set its status to **Resolved**.
4. As **patient**: `/portal/notifications` — a bilingual
   **"You said, we did"** notification confirms the concern was handled.

---

## 5. Journey 3 — journey-aware IPD survey + adaptive drill-down

Shows one template producing different surveys per patient.

**Authoring** (admin, builder):
- Add questions incl. one tagged per module when attaching: e.g.
  `icu_care` (attach with *Module* = `icu`), `surgery_info` (module
  `ot`), `admission_speed` (module `emergency_admission`), plus a `tags`
  question `what_went_wrong` attached with *Module* = **`drilldown`** and
  an untagged core NPS.
- Template instrument **ipd**, publish; trigger rule on event
  **IPD discharge completed** (real-world delay `2880` = 48 h; use 0 for
  the demo).

**Module tags the engine can select** (frozen onto the invitation at
issue time): `emergency_admission` (admission type) · `icu` (any bed
assignment in an ICU ward) · `ot` (an OT booking on the admission) ·
`wait_time` (OPD consult started ≥ 30 min after its estimate).
`drilldown` is reserved — held back until a low score.

**Firing it:** finalize a discharge through the IPD portal
(`/ipd/discharges`: initiate → clear all gates → sign summary →
finalize — see [`../ipd-portal-design.md`](../ipd-portal-design.md)), or
manual-fire `{"event_type":"discharge_completed", …, "admission_id":"<UUID>"}`.

**What to look for in the wizard:**
- A planned, general-ward, no-surgery admission sees only the core
  questions. An emergency ICU surgical admission sees the module
  questions too — same template.
- Tap a low rating → the **drill-down step slides in immediately after**
  ("what went wrong?" chips + optional comment) — once per survey, never
  inflating the advertised length.
- An IPD invitation **cancels** any pending micro-surveys for that
  patient (one comprehensive survey, not three pings) and bypasses the
  fatigue cap.

---

## 6. Journey 4 — cross-department scorecards (employee)

The "Facilities gets rated by the wards it serves" loop.

1. **Author** a template with instrument **scorecard** (a few `likert5`
   items: responsiveness, quality, communication + optional `text`),
   publish.
2. Builder → **Service Graph tab**: create an edge — *Provider (rated)* =
   Facilities, *Consumer (raters)* = Nursing, template = your scorecard,
   cadence 30 days. (Departments come from HR — seed via the HR demo or
   `/hr` → departments.)
3. Force the cycle (or wait ≤ 30 min): see §10. Every **active employee
   of the consumer department** gets an invitation.
4. As **employee** (Anita, if she's in the consumer department): `/employee`
   → **My surveys** card → answer. Note the card's "answers are reported
   anonymously" line.
5. Builder → **Pulse & Scorecards tab**: the provider department's row
   appears under *Department scorecards* — **suppressed until it has ≥
   `FEEDBACK_K_MIN` responses** (default 5; set `FEEDBACK_K_MIN=2` in
   `backend/.env` for small demos).

Ratings land on the **provider** department — that's the row leadership
sees, not the rater's department.

---

## 7. Journey 5 — engagement pulse + eNPS (employee)

1. **Author** a template with instrument **pulse** (2–3 `likert5` items +
   one `nps` — the eNPS question), publish.
2. **Trigger rule** with event **`pulse_cycle`** — here `frequency_cap_days`
   doubles as the cadence (14 = fortnightly).
3. Force the cycle (§10) — **every active employee** is invited.
4. Employees answer from the ESS **My surveys** card.
5. **Pulse & Scorecards tab** (and the XM matrix) show per-department
   avg + **eNPS** (%promoters 9–10 − %detractors 0–6), k-suppressed
   below the floor. There is deliberately **no** screen anywhere that
   shows an individual employee's pulse answers.

---

## 8. Journey 6 — recognition ("high-fives")

No setup needed. As any **employee**: `/employee` → **Recognition**
card → pick a colleague, write one line, **High-five**. The feed is
org-wide and identified by design (the positive channel is public; the
critical channels are the anonymous ones). Self-fives are rejected.

---

## 9. Journey 7 — 360° review (nomination → collection → HITL synthesis)

1. **Author** a template with instrument **three_sixty** (a few
   `likert5` competency items + a `text` verbatim), publish.
2. Builder → **360 Reviews tab**:
   - **Create Slate** — pick the subject employee + the template. One
     open slate per subject.
   - **Nominate raters** — the subject as *Self*, their manager as
     *Manager*, colleagues as *Peer* / *Upward*.
   - **Approve & collect** — the slate locks; if the subject's
     department is a *provider* on any service-graph edge, a
     **cross-department rater is auto-added** (the design's HR example);
     every rater gets an invitation.
3. Raters answer from their ESS **My surveys** card (or token links).
   The tab shows `n/m completed`.
4. As the **subject employee**: `/employee` → **My 360** card — score
   tiles per relation. Anonymity floors are visible truth: *Self* and
   *Manager* show at n≥1; *Peers*/*Partner departments* say **"awaiting
   more responses"** until n≥3, *Team (upward)* until n≥5. No verbatims,
   ever.
5. **HITL synthesis:** in the 360 tab click **Draft AI synthesis**
   (offline DemoClient works without a key). The amber box marked *"not
   visible to the subject"* holds the pending draft — click **Accept**
   and only then does a *Summary* section appear on the subject's My 360
   card. **Reject** discards it.

---

## 10. Journey 8 — doctor flows (ops-flags in, digest out)

As **doctor** (`drsharma`), `/doctor/dashboard`, bottom cards:

- **Flag an ops issue:** category (lab turnaround / pharmacy / OT
  readiness / nursing / equipment / IT / patient safety) + severity +
  optional 1–5 rating + note (**no patient identifiers** — the card says
  so). *Routine* → a signal on the department's card in the XM matrix.
  *Urgent* — or the *patient safety* category regardless — **also opens
  an immediate work item** in `/admin/grievances` ("Ops flag (urgent): …").
- **My patient feedback:** appears once the doctor has attributed
  responses (Journeys 1–2 with this doctor). 30-day NPS (colour-coded)
  vs the specialty's NPS, per-domain score bars, and the **case-mix
  caveat** — always shown, by design. No verbatims: detractor text
  routes through the recovery queue, not to the doctor.

---

## 11. Journey 9 — leadership XM tour

As **admin** or **leadership**: **`/analytics/experience`**.

| Band | What it shows | Fed by |
|---|---|---|
| KPI tiles | Patient NPS · eNPS · ops score · response rate · open/breached recovery items | everything above |
| Department matrix | staff pulse × service scorecard × doctor ops-flags × patient, per department — **"k-anon" badges where the floor suppresses, for leadership too** | Journeys 4/5/8 + patient attribution |
| Top negative themes | drill-down chips patients tapped + implicit signals | Journey 3 + ingestion |
| Recovery queue | open work items, age, assignment, **red "SLA breached" at 72 h** | Journeys 2/8 |

**Implicit signals:** file a public grievance (`/grievance`, no login) →
force the sweep (below) → it appears in the theme list. Negative Aria
voice-call sentiment is ingested the same way. Ingestion is idempotent —
re-running never double-counts.

---

## 12. Demo shortcuts

**Force the 30-min job right now** (cycles + reminders + ingestion):

```bash
cd backend && python3 - <<'EOF'
import asyncio
from app.database import AsyncSessionLocal
from app.services import feedback_service, feedback_xm_service

async def main():
    async with AsyncSessionLocal() as db:
        print("lifecycle:", await feedback_service.run_lifecycle_sweep(db))
    async with AsyncSessionLocal() as db:
        print("cycles:", await feedback_service.run_cycle_sweep(db))
    async with AsyncSessionLocal() as db:
        print("implicit:", await feedback_xm_service.ingest_implicit_signals(db))

asyncio.run(main())
EOF
```

**Find a patient's UUID** (for manual fires): sign in as the patient and
`GET /api/patients/me`, or query SQLite:
`sqlite3 backend/app.db "select id, full_name from patients;"`.

**Loosen the governors for a demo** (`backend/.env`, then restart):
`FEEDBACK_GLOBAL_CAP_DAYS=0` (fire unlimited patient surveys) and
`FEEDBACK_K_MIN=2` (see aggregates with tiny headcounts).

**Frontend without a backend:** `npm run dev:mock` — every feedback
surface has MSW handlers (`frontend/mocks/handlers/feedback.ts`),
including a ready-made wizard at `/feedback/mock-survey-token`.

---

## 13. Troubleshooting — "why didn't my survey appear?"

Work down this list; it's ordered by how often each one is the answer.

| Symptom | Cause → fix |
|---|---|
| Event fired, no invitation | Template still **draft** — rules only fire for published templates (retiring one silently disables its rules). Publish it. |
| Same | Trigger rule **inactive**, or its `event_type` doesn't match the event. Check the Trigger Rules tab. |
| Invitation exists, no banner/card | The rule's **delay** hasn't elapsed — portals only surface invitations past `deliver_at`. Use delay 0 for demos. |
| Second fire returns `[]` | **Per-rule frequency cap** (same rule + respondent inside `frequency_cap_days`) or the **global patient governor** (`FEEDBACK_GLOBAL_CAP_DAYS`, any rule). Different patient, or set the caps to 0. |
| Same event re-fired, still one invitation | Working as intended — **episode-context dedupe** (same template + same appointment/admission never double-invites). |
| Patient's micro-survey vanished | An **IPD discharge invitation superseded it** (status `cancelled`) — the discharge instrument replaces pending micro-surveys. |
| Token link shows "no longer active" | Already submitted (single-use), expired (`expiry_days` after deliver), or superseded. Check the builder's **Invitations tab** for the status. |
| Submit returns 422 "consent…" | Patient respondents must send `consent_policy_version` — the wizard's welcome checkbox does this; raw API calls must include it. |
| Publish returns 422 | The **i18n-parity gate**: the message names exactly which question codes (or `name_hi`) lack Hindi. |
| Pulse/scorecard row shows "Suppressed (k-anonymity)" | Fewer than `FEEDBACK_K_MIN` responses in that department — by design, for every viewer. Lower the floor for demos only. |
| My 360 tile says "awaiting more responses" | Anonymity floors: peers/cross-dept need n≥3, upward n≥5. Add raters or accept the suppression. |
| Synthesis not on the subject's card | It's **pending** — a human must click Accept in the 360 tab (HITL, root rule #2). Rejected drafts are discarded. |
| Scorecard/pulse cycle issued nothing | Cycle stamp gate: the edge's `last_run_at` / rule's `last_fired_at` is inside the cadence window. Wait it out, shorten the cadence, or null the stamp in the DB for a re-demo. |
| Employee endpoints return 403 | The signed-in staff user has **no linked Employee row** (`employees.user_id`). Use the seeded ESS login or link one via HR onboarding. |
| Doctor digest card missing | It self-hides at zero attributed responses in the window — run Journey 1 against that doctor first. |
| Nothing ingested / cycles never run | The APScheduler job runs every 30 min in a live server — for instant results use the §12 snippet. |

---

## 14. Config knobs

| Setting (`backend/.env`) | Default | Effect |
|---|---|---|
| `FEEDBACK_GLOBAL_CAP_DAYS` | `7` | Max one survey per **patient** per window across all rules; IPD bypasses + supersedes. `0` disables. |
| `FEEDBACK_K_MIN` | `5` | k-anonymity floor for every employee aggregate (pulse, eNPS, scorecards, XM matrix). |

Per-template: expiry (7 d) + remind-after (3 d) days. Per-rule: delay
minutes, channel, frequency-cap/cadence days. Per-edge: cadence days.
All editable in the builder — no release needed.

---

*Every claim in this runbook is exercised by
`backend/tests/test_feedback_{foundation,phase1..phase5}.py` (40 tests) —
when in doubt, the tests are the executable version of this document.*
