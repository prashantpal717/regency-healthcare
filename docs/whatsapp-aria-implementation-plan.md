# Aria on WhatsApp — Phase-Wise Implementation Plan
### Regency Healthcare · calibrated to the live `regency-healthcare` codebase · June 2026

> Companion to [`Aria_WhatsApp_Chatbot_Blueprint_2026`](./). This plan grounds the
> blueprint's recommendations against the actual backend (`backend/app/*`) and
> records the strategy decisions taken with leadership.

## Executive summary

Build WhatsApp Aria as a **thin channel adapter on the existing stack** — a new
`routers/whatsapp.py` webhook receiver, a `whatsapp_links` identity table, and a
Redis-backed conversation-state namespace — wrapping the *already-deployed*
`app/aria/*` LangGraph brain and the existing booking/lab/billing/notification
services. **No new CRM, no new booking store, no BSP, no message broker.**
WhatsApp is a delivery channel and a structured-reply collector; Postgres stays
the system of record. The centerpiece (no-show prevention) is an APScheduler job
that fires a Utility template at T-2h and writes confirm/cancel back through
*existing* endpoints, with a hard human-in-the-loop gate before any slot
auto-release. The single largest risk is not technical — it's DPDP consent +
PHI-on-lock-screen + a brand-new WABA's quality rating — so compliance hardening
is a **release gate**, not a final polish step.

## Strategy decisions (locked with leadership)

| # | Decision | Choice |
|---|---|---|
| A1 | Aria reuse vs. unification | **Thin adapter** over existing `app/aria/*`; unification is a separate future project |
| A2 | Integration path | **Direct Meta Cloud API** (no BSP) |
| A3 | LLM provider | **Reuse web Aria's OpenAI GPT-4o-mini** (same prompt + retriever) |
| B4 | Fallback channel | **In-app-only** for MVP (no SMS/voice fallback) → the auto-release human-gate becomes load-bearing |
| B5 | Billing reminder | **Deep-link to portal pay screen** (no inline Razorpay link) |
| B6 | ABDM | **Independent** DPDP `purpose=whatsapp_optin` consent for now |
| C9 | Number | **New WhatsApp number** for the MVP/demo (Regency owns the published helpline number) |
| C10 | Pilot facility | **No pilot site** — all three cities live; canary by cohort instead |
| C11 | Languages | **Hindi + English** at launch |
| D12 | Infra | **AWS Mumbai + managed Redis**; conservative tier-1 WABA ramp |

## Grounding check — verified against the codebase

**Confirmed real:** `app/aria/{graph,nodes,retriever,prompts,state}.py` (LangGraph +
BM25 RAG over `knowledge_base/regency_knowledge.md`); the APScheduler
`register_X(scheduler)` job pattern (`metrics_jitter`, `opd_materialiser`,
`queue_keepalive`, …); the OTP-verified-phone → patient-roster path
(`booking_identity.is_phone_verified` / `verify_and_roster`, Redis-backed, with the
dependent/child roster); `opd_booking_service`, `teleconsult_slot_service`,
`pharmacy_service`, `billing_service`, generic `Consent` model, `audit_log`,
`grievance`.

**Three corrections that shaped this plan:**
1. **The "SMS/IVR (Exotel) fallback" is mostly a stub.** `notification.py`:
   *"SMS dispatch in Phase 1 uses a local stub (logs to file)."* Exotel is wired for
   **voice OTP / voice calls only**. → No real SMS safety net exists.
2. **There is no LangGraph checkpointer.** `graph.py` does a plain `g.compile()`;
   `aria_service` keeps *"no server-side session store."* The web Aria is stateless.
   But **Redis already exists** (`get_redis()`, real ConnectionPool + memory
   fallback) → the WhatsApp conversation-state store is a **new key namespace on
   existing Redis, not new infrastructure**.
3. **Two declared dependencies aren't built:** Razorpay is only an `invoice.py`
   field (no gateway/pay-link code → billing use case deep-links to the portal);
   Teleconsult video remains a gap (→ join-reminder use case stays blocked). Also:
   `NotificationChannel` is a non-native VARCHAR enum and `Consent.purpose` is
   free-text → adding `whatsapp` channel and `whatsapp_optin` consent need **zero
   migration**.

---

## Phase plan

The 10-week build splits into three stages: **MVP** (P0–P3, the no-show engine
end-to-end), **Conversational + Hardening** (P4–P6), **Production** (P7).
Steady-state team: **1.0 Backend** (owner), **0.5 AI/ML**, **0.5 Frontend**,
**0.5 QA**, **0.25 DevOps**, **0.25 PM**, **~0.1 DPO/Compliance** (gating).
Estimates below are person-weeks (pw).

### Phase 0 — WABA & platform setup `Week 1`
- **Goals:** Stand up the Meta side and the secrets/infra plumbing so engineering
  isn't blocked by external verification lead time.
- **Deliverables:** Meta Business Manager + WhatsApp Business Account;
  **new phone number provisioned** (keeps the demo isolated from Regency's owned
  helpline number); Embedded Signup; display-name / green-tick verification
  *submitted* (lead time is outside our control — start day 1); System User +
  permanent access token stored in the existing secrets path (`app/config.py`
  settings, never in code per hard-rule #3); webhook callback URL + verify-token
  registered; sandbox test number sending/receiving.
- **Integrations:** None yet (infra only).
- **Risks:** Display-name verification can take days–weeks → keep it off the
  critical path. New number means **zero existing 24h sessions** — every first
  contact is template-gated (factored into P3).
- **Effort:** ~1.5 pw (0.25 DevOps + 0.25 PM + Meta admin). Mostly waiting;
  engineering proceeds in parallel.
- **Exit:** WABA verified; test message round-trips through Meta sandbox; token
  retrievable from settings in a deployed env.

### Phase 1 — Webhook foundation + outbound sender + templates `Weeks 2–3`
- **Goals:** A production-grade ingress/egress for WhatsApp, plus the first
  approved templates.
- **Deliverables:**
  - `routers/whatsapp.py`: `GET /api/whatsapp/webhook` (Meta verify handshake) +
    `POST` inbound. **Every POST verified against `X-Hub-Signature-256`
    (HMAC-SHA256, app secret) before any processing** — reject unsigned/invalid
    outright.
  - **Idempotency** on Meta's `message_id` (dedupe before any write — Meta retries
    on timeout). Reuse the existing Redis (`get_redis()`) for the dedupe set with TTL.
  - `whatsapp_message` model (inbound + outbound log, status lifecycle:
    queued→sent→delivered→read→failed) — extends the existing `Notification`
    pattern; add `whatsapp` to the `NotificationChannel` enum (**no migration**).
  - `whatsapp_service.send_template()` / `send_text()` (outbound to Meta Cloud
    API), with structured error capture on send failures.
  - Submit first **3 Utility templates** (EN+HI): no-show confirmation, appointment
    confirmation, report-ready.
- **Integrations:** Redis (idempotency + send dedupe), `audit_logs` (inbound/
  outbound recorded from day one — do *not* repeat the grievance module's
  structlog-only gap).
- **Risks:** Template rejection cycles (copy too promotional → Marketing
  reclassification). Mitigate by drafting copy with the DPO and keeping it strictly
  transactional.
- **Effort:** ~5 pw (3 BE + 1 QA + 0.5 DevOps + DPO copy review).
- **Exit:** Webhook receiving live signed traffic; idempotency proven under
  duplicate delivery; first 3 templates **Approved** in Meta.

### Phase 2 — Identity linking + opt-in consent `Weeks 3–4` *(overlaps P1)*
- **Goals:** Resolve a `wa_id` to the right patient, safely, and capture WhatsApp
  opt-in as first-class DPDP consent.
- **Deliverables:**
  - `whatsapp_links` table: `wa_id ⇄ patient_id`, link timestamp, link method.
  - **Auto-link** when an inbound `wa_id` matches an already-OTP-verified phone —
    **reuses the existing `booking_identity.is_phone_verified` / `verify_and_roster`
    path** (already Redis-backed, already handles the dependent/child roster). A
    returning patient resolves with no re-entry.
  - **"Who is this for?"** Interactive List when one `wa_id` maps to multiple
    patients (family number) — reuses the existing roster/dependent pattern, *not*
    the HTTP `X-Acting-For` header (a web-session construct; WhatsApp needs the
    conversational equivalent).
  - **WhatsApp opt-in** = new `Consent` row, `purpose="whatsapp_optin"`, with the
    same `version` + `granted_at` + `ip_address`/source pattern (**no schema
    migration** — `purpose` is free-text). Opt-out: any "STOP"/"बंद करें" inbound
    flips `is_active=False` and halts all non-service outbound.
- **Integrations:** `patient_service`, `booking_identity`, `Consent` model,
  `audit_logs` (consent grant/withdraw logged).
- **Risks:** Wrong auto-link = PHI to the wrong person. Mitigate: only auto-link on
  a *verified* phone; require an explicit "who is this for?" tap before any
  patient-specific content when the roster has >1 member; never infer from name text.
- **Effort:** ~5 pw (2.5 BE + 1 AI/ML for the conversational roster flow + 1 FE
  consent surfacing in portal + 0.5 QA).
- **Exit:** A returning patient's number resolves to their record with no re-entry;
  opt-in and opt-out both produce auditable `Consent` rows.

### Phase 3 — No-show prevention (the core ask) `Weeks 4–5`
- **Goals:** The requested end-to-end flow, with patient-safety guardrails, on real
  endpoints.
- **Deliverables:**
  - `tasks/whatsapp_reminders.py`: APScheduler job (registered via the established
    `register_X(scheduler)` pattern, like `opd_materialiser`) running every 15 min,
    querying confirmed OPD-token + Teleconsult bookings starting in ~2h not yet
    checked.
  - **T-2h template** with two Interactive Reply Buttons: *Yes, confirmed* /
    *No, can't make it*.
  - Webhook handler routes the button reply: **Yes** → `confirmed_by_patient` flag
    (slot retained, informational); **No** → calls the **existing cancel-with-reason
    endpoint** (`reason=patient_declined_whatsapp`), slot returns to the pool via the
    same flow Front Desk/public site use — **no new slot-state logic**.
  - **Free-text replies** → narrow rule-based confirm/decline classifier
    (Hindi/English/Hinglish) with a tight confidence band; **anything ambiguous is
    NOT interpreted by the LLM** and is treated as no-clear-answer.
  - **No-response / ambiguous handling:** one nudge at T-30m; if still unclear at
    T-15m → **flag Front Desk for a human call-back, never silent auto-cancel** —
    mandatory for Renal/Oncology/IVF. (A literal auto-release variant for low-stakes
    OPD-only can be scoped separately, off by default.)
- **Integrations:** `opd_booking_service`, `teleconsult_slot_service`, Front Desk
  alerting (existing notification/alert mechanism), `audit_logs` (every release
  written).
- **Risks (highest in the build):** A generative model misreading
  *"haan thoda late ho jaunga"* and auto-cancelling a cancer slot. Closed by:
  buttons-first, rule-based (not LLM) free-text gate, and the human step before
  high-stakes release. **In-app-only fallback makes this gate load-bearing** —
  there's no SMS safety net catching a missed WhatsApp, so silence must never equal
  auto-cancel.
- **Effort:** ~6 pw (3.5 BE + 1 AI/ML classifier + 1.5 QA incl. adversarial
  Hinglish test set).
- **Exit:** A real test booking is confirmed *and* (separately) released entirely
  through existing endpoints, triggered by a WhatsApp reply; the ambiguous-reply
  path provably routes to a human, not an auto-cancel. **← MVP complete.**

### Phase 4 — Aria conversational adapter `Weeks 6–7`
- **Goals:** Inbound FAQs answered with the *same* brain, *same* escalation as web
  Aria.
- **Deliverables:**
  - WhatsApp channel adapter invoking the **existing compiled graph**
    (`app/aria/{graph,nodes,retriever,prompts}`) keyed by `wa_id`. Because the web
    graph is **stateless**, the adapter maintains its own **short-TTL conversation
    state in the existing Redis** — a new key namespace, **not new infrastructure**.
  - WhatsApp **formatting node**: caps bubble length, converts paragraph answers
    into **Interactive Reply Buttons (≤3)** and **List Messages (≤10)** for
    structured choices (specialty pickers, yes/no, date pickers) — also the cleanest
    lever for the low-literacy "tap-don't-type" goal.
  - **Clinical firewall is inherited, identical, non-negotiable:** any
    symptom/diagnosis/triage input hits the *same* fixed escalation the web/phone
    Aria use — no WhatsApp-specific leniency. Emergency-coded input routes to
    **92 2805 2805 / 108 / 112**; the bot never handles it.
  - Hand-off to Front Desk via the existing alert mechanism with full conversation
    context; patient sees *"Connecting you to our team…"* not silence.
  - GPT-4o-mini reused as-is — same prompt, same retriever; bilingual EN/HI
    detect-and-respond.
- **Integrations:** `app/aria/*`, `aria_service`, Redis (session), Front Desk alerts.
- **Risks:** 24-hour window — free-form Aria replies are only allowed inside an open
  service window (opened by the patient's inbound message); outside it,
  template-only. The adapter must enforce this.
- **Effort:** ~5 pw (2 AI/ML + 2 BE + 1 QA).
- **Exit:** A free-text FAQ on WhatsApp returns the *same answer and same escalation
  behavior* as web Aria; a triage-adjacent message escalates identically.

### Phase 5 — Remaining outbound use cases `Week 8`
- **Goals:** Light up the rest of the Utility library in priority order, reusing
  existing event types.
- **Deliverables (templates + triggers, all deep-link / no-PHI-in-body):**

  | Use case | Trigger | Existing hook |
  |---|---|---|
  | Appointment confirmation | booking success (any channel) | `appointment_confirmed` event |
  | Report-ready (deep link only, **no values**) | lab status → released | `lab_report_released` event |
  | Billing reminder | invoice past due | `invoice_generated`; **deep-link to portal pay screen** (no Razorpay link) |
  | Refill reminder | refill-due flag | `refill_approved` / medications module + Reorder button → existing refill flow |
  | Pharmacy ready-for-pickup | tracker → Ready | `prescription_ready` event / `pharmacy_service` |

  - **Deferred deliberately:** Teleconsult-join reminder (**blocked** until native
    in-platform video exists — linking to a non-Regency video tool would breach NMC
    Telemedicine Guidelines 2020). Post-discharge and chronic-care recurring
    reminders → P2 backlog.
- **Integrations:** `billing_service`, lab/pathology lifecycle, `pharmacy_service`
  tracker, medications module — all via existing events; the notification layer just
  gains a `whatsapp` channel.
- **Risks:** Specialty names alone (Oncology/IVF/Renal) leak on a lock-screen
  preview → templates carry **generic copy + secure deep link**, reviewed by the DPO
  before Meta submission.
- **Effort:** ~4 pw (2 BE + 1 FE + 1 QA + DPO copy review).
- **Exit:** Each use case fires from its real trigger into an approved template; no
  clinical specifics appear in any message body.

### Phase 6 — Compliance hardening (release gate) `Week 9`
- **Goals:** Make DPDP defensible *before* go-live — treat as a gate, not a
  formality.
- **Deliverables:** Audit-coverage assertion test — **every** WhatsApp-triggered
  state change (slot release, consent change, payment reference, link/unlink) writes
  to `audit_logs` (closing, not repeating, the grievance gap); **retention +
  erasure** path for WhatsApp message logs (defined period + deletion job, wired to
  the patient erasure-rights flow); rate-limit + send-failure handling (backoff,
  dead-letter, status reconciliation from delivery webhooks); **DPO/Grievance-Officer
  sign-off** on all consent language and template copy.
- **Integrations:** `audit_logs`, grievance/DPO queue, erasure workflow.
- **Risks:** Go-live pressure tempting a skip → make sign-off a hard checklist with a
  named owner.
- **Effort:** ~3.5 pw (2 BE + 1 QA + 0.5 DPO).
- **Exit:** DPDP review checklist **signed**; audit-coverage test green; erasure
  proven on a test conversation. **← Release gate.**

### Phase 7 — Controlled production rollout (cohort canary) `Week 10+`
- **Goals:** Ship to all three cities (no pilot facility) **while still ramping
  safely** under Meta's tier limits and the brand-new number's quality rating.
- **Deliverables:** Since there's no single-facility blast-radius control, the
  canary is **by cohort, not by site**: start with **low-stakes OPD-only** no-show +
  confirmation use cases; **exclude Renal/Oncology/IVF from any auto-release**
  (human-confirm only) for the first two weeks; ramp daily send volume *under* the
  WABA tier ceiling and request the next tier *before* hitting it; add a **WhatsApp
  channel-health tile** to the existing Operations Dashboard (delivery rate, quality
  rating, opt-out rate, escalation rate, auto-release count). Two weeks of
  human-in-the-loop monitoring of every auto-released slot.
- **Integrations:** Operations Dashboard, `audit_logs`, Meta quality-rating webhook.
- **Risks:** New WABA starts in a low tier; a quality-rating dip (spammy timing,
  opt-outs) throttles the number for *all* cities at once → conservative timing,
  opt-out honored instantly, volume ramps with quality.
- **Effort:** ~4 pw across the window (1.5 BE + 1 FE dashboard + 1 QA + 0.5
  DevOps/monitoring) + ongoing on-call.
- **Exit:** All 3 cities live; zero incorrect auto-release in the monitoring window;
  WABA quality rating stays green; next tier requested ahead of the ceiling.

---

## Architecture overview

### Component & data flow

```mermaid
flowchart TB
    P["Patient WhatsApp"]

    subgraph META["Meta WhatsApp Cloud API — direct, no BSP"]
        MC["Cloud API · Templates · 24h session window"]
    end

    subgraph NEW["NEW — WhatsApp channel (thin adapter)"]
        WH["routers/whatsapp.py<br/>GET verify · POST inbound<br/>X-Hub-Signature-256 · idempotency on message_id"]
        ID["Identity Link<br/>whatsapp_links: wa_id to patient_id<br/>auto-link on OTP-verified phone"]
        AD["Aria Channel Adapter<br/>wraps app/aria/{graph,nodes,retriever,prompts}<br/>+ WhatsApp formatting node (buttons/lists)"]
        ST["Conversation State<br/>existing Redis · short TTL · keyed by wa_id"]
        SND["whatsapp_service.send_template / send_text<br/>+ whatsapp_message log"]
        SCH["tasks/whatsapp_reminders.py<br/>APScheduler T-2h scan (register_X pattern)"]
    end

    subgraph CORE["EXISTING Regency services — reused, not duplicated"]
        BK["opd_booking_service · teleconsult_slot_service"]
        OTHER["patient_service · billing_service · pharmacy_service<br/>lab lifecycle · notification (whatsapp channel)"]
        CON["Consent (purpose=whatsapp_optin)"]
        FD["Front Desk alerts · grievance/DPO queue"]
        AU["audit_logs"]
    end

    P <--> MC
    MC -->|inbound webhook| WH
    SND -->|outbound| MC
    WH --> ID
    WH --> AD
    AD <--> ST
    AD --> CORE
    ID --> CORE
    SCH --> BK
    SCH --> SND
    WH -->|confirm/cancel reply| BK
    AD -->|clinical/ambiguous| FD
    CORE --> AU
    SND --> AU
    CON --> AU
```

### No-show flow (the core ask)

```mermaid
sequenceDiagram
    participant S as Scheduler (T-2h)
    participant W as whatsapp_service
    participant M as Meta Cloud API
    participant P as Patient
    participant H as Webhook handler
    participant B as Booking service (existing)
    participant F as Front Desk
    participant A as audit_logs

    S->>B: query confirmed bookings starting ~2h, not yet checked
    S->>W: send no-show Utility template (Yes / No buttons)
    W->>M: template message
    M->>P: "Still coming for [Doctor] at [time]?"
    P->>M: taps button OR free text
    M->>H: inbound (signature verified, deduped on message_id)
    alt Yes (button)
        H->>B: mark confirmed_by_patient (slot retained)
        H->>A: log confirm
    else No (button) / clear decline (rule-based)
        H->>B: existing cancel-with-reason (patient_declined_whatsapp)
        H->>A: log release
    else Ambiguous free text / no response
        H->>F: flag for human call-back (mandatory: Renal/Onco/IVF)
        Note over H,F: never silent auto-cancel — in-app-only fallback
    end
```

### WhatsApp-specific requirements (non-negotiable constraints)
- **Template approval:** all business-initiated outbound uses pre-approved
  **Utility** templates (transactional → lower cost, lower approval bar than
  Marketing). Marketing-adjacent use cases (NPS, camps) require **explicit opt-in**
  and separate approval; deferred to P3 backlog. Build a 1–2 week buffer for approval
  cycles.
- **24-hour service window:** a patient's inbound message opens a 24h window in which
  Aria may send **free-form** replies; outside it, **template-only**. The adapter
  tracks window state per `wa_id` and refuses free-form sends when closed. A *new
  number has no open windows on day one* — every cold-start is template-gated.
- **Opt-in / opt-out:** opt-in captured as a DPDP `Consent` row before the first
  business-initiated message; "STOP" honored instantly (halts non-service outbound,
  logs to `audit_logs`). Opt-out state checked before every scheduled send.
- **WABA compliance & tiers:** new numbers start in a low messaging tier; tier grows
  with verified volume + quality rating (green/yellow/red). Quality dips throttle the
  number across all three cities at once → conservative send timing and instant
  opt-out honoring protect the asset.

---

## Open assumptions

1. **Team & timeline:** team shape is 1.0 BE, 0.5 AI/ML, 0.5 FE, 0.5 QA, 0.25
   DevOps, ~0.1 DPO over **~10 calendar weeks**, no hard external go-live date. If a
   board/campaign date exists, P5–P7 compress first.
2. **Volume:** no per-day appointment numbers given → assumed a **conservative
   tier-1 WABA ramp** and built the canary around it.
3. **Booking endpoints expose what's needed:** assumed `opd_booking_service` /
   `teleconsult_slot_service` already have a **cancel-with-reason** and a confirm/flag
   path callable server-side from the scheduler. A 1-day spike in P3 confirms it.
4. **Lab "released" and pharmacy "Ready" emit hookable events** for the notification
   layer (the `NotificationEventType` enum strongly suggests yes).
5. **Prod Redis is managed (ElastiCache)** in AWS Mumbai; the in-process
   `_MemoryRedis` fallback is dev-only and never serves the WhatsApp session store in
   prod.
6. **New number is acceptable for the MVP/demo;** a later migration to Regency's
   owned/published number is a separate, deliberate cutover (see recommendations).
7. **Hindi + English only** at launch; ta/te/bn/mr are out of scope for v1.
8. **GPT-4o-mini text quality on Hinglish** is adequate for FAQ (no STT step).

---

## Recommendations (gaps & improvements)

1. **"No pilot site" still needs a canary — by cohort, not by facility.** The
   WhatsApp channel and its new number start at the bottom of Meta's tier ladder with
   no quality history. Ramp: OPD-only low-stakes first, Renal/Onco/IVF excluded from
   auto-release for two weeks, volume under the tier ceiling.
2. **In-app-only fallback raises the stakes on the auto-release gate.** With no
   SMS/voice safety net, a missed WhatsApp = silence, so the
   human-call-back-before-release step is the thing standing between a network blip
   and a wrongly-cancelled oncology slot. Cheap fast-follow: reuse the existing
   Exotel **voice** path as a fallback for *only* the no-show check on high-stakes
   departments.
3. **Plan the number migration now.** Two contact points is itself a trust risk —
   document the cutover (port/re-verify onto the owned number, migrate
   `whatsapp_links`, re-trigger opt-in if the displayed number changes) as a known P8
   item.
4. **Audit the phone-Aria (Sarvam) knowledge source — separate ticket.** If
   phone-Aria reads a *copy* of `regency_knowledge.md` rather than the file itself,
   drift already exists between two channels before WhatsApp adds a third.
5. **Add the Operations channel-health tile early and watch opt-out rate** as a
   leading indicator of a quality-rating drop.
6. **Delivery-status reconciliation** (the blueprint under-specifies this): consume
   Meta's async `sent/delivered/read/failed` status webhooks into `whatsapp_message`
   so "did the patient actually receive the no-show check?" is answerable — it feeds
   the decision to escalate to a human. Scoped into P6.

---

*Prepared for Regency Healthcare Ltd. Grounded against the live `regency-healthcare`
backend; architectural choices carry explicit trade-offs for the team to weigh.*
