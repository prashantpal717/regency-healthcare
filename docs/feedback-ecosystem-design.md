# Regency Feedback Ecosystem — Strategy & Architecture Design

**Status: DRAFT — awaiting approval. No code has been written.**

Scope: a unified, intelligent feedback platform spanning the Patient
portal, Employee portal (ESS), Doctor portal, and a Leadership / Admin
command centre — designed against industry benchmarks (Press Ganey,
Medallia, Qualtrics · Culture Amp, Lattice, 15Five) and grounded in the
subsystems this monorepo already ships (appointment / encounter / IPD
state machines, department graph, HR appraisal cycles, grievance
tickets, WhatsApp outbound queue, LangGraph analytics, DPDP consent +
audit middleware).

---

## 1. Benchmark Insights

### 1.1 Patient-experience platforms

**Press Ganey** (the healthcare PX incumbent)

| Feature | Takeaway for Regency |
|---|---|
| Surveys tied to *regulated instruments* (HCAHPS/OAS CAHPS) plus custom items | Structure our IPD survey around the Indian analogue — NABH Patient Rights & Education standards + planned CAHPS-style domains (communication, responsiveness, cleanliness, discharge info, medication explanation) — so scores are benchmarkable, not ad-hoc |
| Unit-level attribution (scores roll up to ward / department / physician) | Every response must carry structured context links (department, ward, doctor, service), not free text — attribution is a data-model concern, day one |
| "Service recovery" alerting — a very low score pages a manager within minutes | Detractor responses must open a work item automatically. We already have the grievance system (`open → in_progress → resolved → closed`); reuse it as the recovery queue instead of building a parallel one |
| Correlation of workforce engagement with patient experience | The single biggest argument for one unified ecosystem instead of three silos: leadership must be able to plot ward-level eNPS against ward-level patient NPS |

**Medallia** (signal capture + operational closed loop)

| Feature | Takeaway |
|---|---|
| "Signals, not surveys" — captures feedback at every touchpoint incl. passive signals (call transcripts, app behaviour) | Treat our Aria voice transcripts, grievance texts, and WhatsApp replies as *implicit* feedback signals feeding the same analytics pipe as survey answers |
| Real-time text analytics: themes, sentiment, urgency scoring on verbatims | Run every free-text answer through our existing OpenAI/LangGraph pipeline for sentiment + theme tags (HITL rules apply to anything persisted as an "insight") |
| Role-based dashboards — a ward nurse sees her ward, the CXO sees the org | Mirrors our RBAC exactly: department heads see their department; `leadership_analytics` sees everything |
| Closed-loop tracking: every negative signal has an owner, an SLA, and a resolution note that feeds back to the respondent | "You said → we did" messaging back to patients closes the trust loop and lifts future response rates |

**Qualtrics XM** (survey intelligence)

| Feature | Takeaway |
|---|---|
| Conditional branching / display logic driven by embedded data | Our surveys must be *assembled per respondent* from a question bank keyed to what actually happened (services consumed, departments touched), not static forms |
| Question-level A/B and fatigue management (contact frequency rules) | Global frequency caps per patient (e.g. max 1 survey / 7 days, dedupe across touchpoints) or response rates collapse |
| ExpertReview (methodology guardrails: scale consistency, double-barrelled question detection) | Encode a small set of authoring rules in the admin survey-builder (5-point scales only, one concept per question, Hindi parity required before publish) |
| Stats iQ / Driver analysis (which item most predicts NPS) | Phase-2 analytics: per-department key-driver ranking so leadership fixes what moves the number |

### 1.2 Employee / peer feedback platforms

**Culture Amp**

| Feature | Takeaway |
|---|---|
| Engagement surveys with validated question library + industry benchmarks | Ship a curated, versioned question bank (engagement, wellbeing, manager effectiveness) rather than letting each HR admin freestyle |
| Anonymity by design — reports only render above a minimum respondent count | Hard k-anonymity rule (n ≥ 5 default, configurable) enforced in the *query layer*, not the UI |
| Action plans attached to survey results | Every engagement report ends in trackable actions with owners — reuse the same closed-loop work-item mechanics as patient service recovery |

**Lattice**

| Feature | Takeaway |
|---|---|
| 360 reviews woven into the performance cycle (self + manager + peers + upward) | Do **not** build a second appraisal system. Extend the existing `AppraisalCycle / Appraisal / AppraisalGoal` slice with peer + upward + cross-department reviewer sets |
| Reviewer nomination with manager approval | Employee nominates peers; manager approves the slate; system auto-adds mandatory raters (direct manager, service-relationship departments) |
| Competency-based questions varying by role | Question bank keyed by designation family (clinical, nursing, facilities, admin) |

**15Five**

| Feature | Takeaway |
|---|---|
| Lightweight weekly/fortnightly pulse (2–4 questions, < 2 min) | Pulse cadence beats annual censuses for a hospital's shift-based workforce; deliver in ESS dashboard + optional WhatsApp |
| High-fives / recognition as a first-class feedback type | Positive peer recognition (visible, non-anonymous) balances the anonymous critical channels and drives adoption |
| Manager "Best-Self" 1:1 agendas fed by pulse answers | Later phase: surface a manager digest — "3 pulse flags on your team this fortnight" |

### 1.3 Synthesis — the seven principles we adopt

1. **Event-triggered, never manual** — feedback requests fire from state
   machines the platform already has (appointment completed, encounter
   closed, discharge workflow done, GRN posted, housekeeping task closed).
2. **Context-assembled surveys** — questions are selected per respondent
   from a bank, driven by the journey graph (which departments/services
   were actually touched).
3. **One signal store** — patient, employee, and doctor feedback land in
   one polymorphic schema so leadership can correlate across populations.
4. **Closed loop or nothing** — every detractor/critical signal becomes
   an owned work item with an SLA; resolution is communicated back.
5. **Anonymity as a query-layer guarantee** for employee/upward feedback
   (k-anonymity threshold), with identified channels reserved for
   recognition and service recovery.
6. **AI assists, humans decide** — sentiment/theme tagging is automatic
   metadata; any AI-*written* summary or insight persists only through
   the existing HITL accept/reject gate (root rule #2).
7. **Benchmark-shaped instruments** — NABH/CAHPS-style domains for
   patients, validated engagement constructs for employees, so scores
   mean something over time.

---

## 2. Workflow Architecture

### 2.0 Shared engine (used by all four portals)

One backend feedback engine, four portal surfaces. Conceptual components:

```
Domain events                 Feedback Engine                     Surfaces
──────────────               ─────────────────────────────       ─────────────────
appointment.completed   →    Trigger rules (event → template,    Patient portal card
encounter.closed        →      eligibility, frequency caps,      Employee ESS card
discharge.completed     →      delay, channel)                   Doctor portal card
appraisal_cycle.opened  →    Survey assembler (question bank     WhatsApp deep-link
housekeeping.closed     →      × journey context × language)     Public kiosk QR (later)
pulse schedule (cron)   →    Invitation lifecycle (issued →
                               reminded → completed/expired)
                             Response store + audit
                             Analytics jobs (scores, themes,
                               sentiment, alerts)
                             Closed-loop dispatcher (detractor
                               → grievance/work item + SLA)
```

- **Trigger rules** are data, not code: `event type → survey template,
  delay (e.g. T+2h post-OPD, T+48h post-discharge), channel priority,
  frequency-cap policy, consent requirement`. Admins tune them without
  releases.
- **Invitation lifecycle** runs on the existing APScheduler job pattern:
  issue → remind once → expire (default 7 days patient / cycle-bound for
  staff). All sends go through the existing notification + WhatsApp
  outbound queue rather than a new delivery path.
- **Frequency governor**: per-person rolling caps and cross-survey
  deduplication (a patient discharged today does *not* also get the
  pharmacy micro-survey; the discharge instrument embeds a pharmacy
  section instead).

### 2.1 Patient portal — service-based, intelligent

**Touchpoint catalogue and triggers**

| Touchpoint | Trigger event (already in the platform) | Timing | Instrument |
|---|---|---|---|
| Post-appointment (teleconsult or visit) | `Appointment.status → completed` | +2 h | Micro-survey: 3–5 items + NPS |
| Post-OPD visit | `Encounter.status → closed` for OPD encounters | +2 h | OPD instrument, journey-assembled |
| Post-IPD / discharge | `DischargeWorkflow → completed` | +48 h (patient is home, settled) | Full inpatient instrument (10–15 items, CAHPS-style domains) |
| Pharmacy dispense (standalone) | Pharmacy order dispensed with no same-day encounter survey pending | +4 h | 2-item micro-pulse |
| Lab visit / home collection (standalone) | Report released / collection completed | +4 h | 2-item micro-pulse |
| Grievance resolution | `GrievanceTicket → resolved` | +24 h | 2-item "was it truly resolved?" check |

**Intelligent assembly (the differentiator).** The assembler walks the
patient's journey for that episode and selects question modules:

- IPD example: admission via emergency → *admission-speed module*; used
  OT → *surgical-communication module*; ward `ICU-2` → items attributed
  to that ward; ≥3 nursing interactions → *nurse responsiveness module*;
  discharge meds dispensed → *medication-counselling module*. A 4-day
  surgical stay and a 1-day observation stay produce different surveys.
- OPD example: token wait time (from OPD session data) exceeds threshold →
  include *wait-time module* and pre-fill the observed wait for the
  analytics record.
- Adaptive branching at answer time: any item scored ≤ 2/5 opens one
  targeted drill-down ("What went wrong?" + tags + optional free text) —
  Qualtrics-style display logic, capped so the survey never exceeds its
  advertised length.

**Journeys.** In-portal: a "How was your visit?" card on the dashboard +
a Feedback tab listing open invitations; caregiver acting-for context is
respected (a caregiver may answer *on behalf of* the patient, recorded as
such). Off-portal: WhatsApp message with a tokenised deep link (no login
required, single-use, expiring) — critical for response rates in
Kanpur/Lucknow/Gorakhpur demographics. Both surfaces bilingual (en/hi
parity, root rule #6).

**Closed loop.** NPS 0–6 or any item ≤ 2 → auto-create a service-recovery
item in the grievance queue, tagged with department + episode links,
SLA-tracked; on resolution the patient gets a "you said, we did" note.
Consent: feedback participation is covered by an explicit consent purpose
captured with timestamp + policy version (DPDP rule #4); every response
write is audit-logged.

### 2.2 Employee portal — 360° and cross-departmental

Two distinct systems that share the engine but must not be conflated:

**A. Operational / cross-departmental service feedback** (continuous,
about *departments-as-service-providers*, lightly identified or
role-anonymous):

- A **department service-relationship graph** (seeded by HR, editable):
  Facilities/Cleaning *serves* wards, OT, lab, front desk; IT *serves*
  everyone; Stores/Inventory *serves* nursing + pharmacy; HR *serves* all
  employees. Edges declare: rater population (e.g. nurse-in-charge per
  ward), cadence (monthly), and instrument (4-item service scorecard:
  responsiveness, quality, communication, one verbatim).
- **Event-triggered micro-ratings** where the platform already records
  the hand-off: closing a `HousekeepingTask` can prompt the requesting
  ward's shift lead for a 1-tap rating; a GRN receipt can prompt the
  indenting store. Zero-friction, embedded in the existing screens.
- Example 1 from the brief resolves to: Cleaning/Facilities receives a
  monthly scorecard aggregated from every ward/department edge that
  points at it, trending by location and shift.

**B. 360° developmental feedback** (cyclical, about *individuals*,
anonymous below threshold):

- Extends the existing `AppraisalCycle` machinery: a cycle can now carry
  a 360 component. Reviewer slate per subject = self + manager (upward
  included) + 3–5 nominated peers (manager-approved, Lattice-style) +
  auto-added cross-department raters derived from the service graph
  (an HR employee's slate automatically includes representatives of
  departments HR serves — example 2 from the brief).
- Competency question sets keyed by designation family; 1–5 scales
  consistent with the existing appraisal rating scale so results can sit
  beside `AppraisalGoal` scores.
- Anonymity: individual 360 answers are never shown raw to the subject;
  the subject sees aggregated themes only when ≥ 3 peer responses exist;
  upward feedback to managers renders only at n ≥ 5 (Culture Amp rule).
  AI-drafted synthesis of verbatims goes through the HITL gate before a
  manager can attach it to an appraisal.
- **Engagement pulse**: fortnightly 3-question pulse on the ESS dashboard
  (+ optional WhatsApp), rotating through validated engagement
  dimensions; eNPS quarterly. Department-level results only, k-anonymous.
- **Recognition ("high-five")**: identified, public-by-default positive
  feedback between any two employees, feeding a recognition feed on the
  ESS dashboard and a count into the leadership view.

### 2.3 Doctor portal — clinical, peer, and facility feedback

Doctors are both heavy *providers* and sensitive *subjects* of feedback,
so the design splits three flows:

- **Doctor → operations (giving).** A persistent, low-friction "Flag an
  ops issue" affordance in the doctor portal (and post-OT / post-ward-round
  micro-prompts): rate + tag facility support — OT readiness, lab TAT,
  pharmacy availability, nursing support, equipment, IT. Tags map to the
  department graph so a cardiologist's complaint about lab turnaround
  lands on the lab department's scorecard next to the nurses' ratings of
  the same lab. Urgent flags (patient-safety category) bypass analytics
  and open an immediate work item.
- **Doctor ↔ doctor (peer).** Two lanes: (1) structured peer review
  within the 360/appraisal cycle for credentialed privileges (feeds the
  existing credentialing/CME evidence trail); (2) episodic peer feedback
  on shared cases — referral quality, handover quality after an IPD
  transfer between treating doctors — triggered by the transfer/referral
  events, anonymous-below-threshold like employee 360.
- **Doctor as subject (receiving).** Patient feedback attributed to a
  doctor is delivered as a *monthly digest*, not raw drip: NPS trend,
  domain scores vs. specialty median, theme summary (AI-tagged, HITL for
  any written narrative), and case-mix caveat displayed prominently
  (surgeons with complex cases are not naively ranked against OPD
  physicians). Individual detractor verbatims route to the medical
  director's service-recovery queue first — never straight to a public
  score — mirroring Press Ganey's physician-comms best practice and
  keeping medico-legal exposure controlled.

### 2.4 Leadership / Admin command centre

A new **Experience (XM) section inside the existing Analytics/BI portal**
(`leadership_analytics` / `admin` roles) rather than a separate portal —
leadership already lives there, and the LangGraph analytics plumbing is
already mounted.

**Layer 1 — Executive overview (single screen):**
patient NPS · eNPS · doctor-ops satisfaction, each with trend and
branch filter (Kanpur / Lucknow / Gorakhpur); response-rate health;
open service-recovery items vs. SLA; top 5 rising negative themes across
*all* populations this month.

**Layer 2 — Correlation & drivers (the moat):**
- Ward/department matrix: patient scores × staff pulse × ops scorecard
  on one heatmap — the Press Ganey engagement↔experience correlation,
  possible only because all three populations share one signal store.
- Key-driver ranking per department (which item most predicts its NPS).
- Cross-department friction map: service-graph edges coloured by
  scorecard trend (e.g. "wards → housekeeping" edge turning red across
  two branches = systemic, not local).

**Layer 3 — Operational drill-down:**
department/ward/doctor drill pages with theme clouds, verbatims
(PII-redacted, anonymity thresholds enforced server-side), episode links
for authorised roles, and the closed-loop queue (owner, age, SLA breach).
Every widget answers "so what?" with a "create action" button that opens
an owned work item.

**Governance:** department heads see their own subtree only; anonymity
thresholds are enforced in the query layer for every consumer including
admins; all dashboard access to patient-linked verbatims is audit-logged.

---

## 3. Data Strategy

### 3.1 Conceptual model (no code — entities and links only)

**Definition side**
- `question` — versioned bank item: text (en+hi), scale type, competency
  or CAHPS-style domain tag, applicable populations/designation families.
- `survey_template` — versioned, assembled from question *modules*;
  declares instrument type (micro / OPD / IPD / pulse / 360 / scorecard).
- `trigger_rule` — event type + conditions → template, delay, channel
  priority, frequency-cap policy, consent purpose. Data-driven.
- `service_relationship` — directed department→department edge with rater
  population, cadence, instrument (powers cross-dept scorecards and 360
  auto-raters).

**Collection side**
- `feedback_invitation` — one issued request: respondent (patient /
  caregiver-acting-for / employee / doctor), template version, channel,
  single-use token, lifecycle status, expiry.
- `feedback_response` + `feedback_answer` — submission and per-question
  answers. Two link groups on the response:
  - **Context links** (what it is about): episode FKs — appointment,
    encounter, admission, pharmacy order, lab order, housekeeping task,
    grievance ticket — all nullable, populated per touchpoint.
  - **Subject links** (who/what is rated): polymorphic subject =
    department | employee | doctor | ward | service-line | facility.
- **Respondent identity vault**: for anonymous-class instruments (360,
  pulse, upward) the response row carries only a salted respondent hash +
  cohort attributes (department, tenure band); the hash↔identity map
  lives in a separate restricted table used solely for dedupe/reminders
  and is purged when the cycle closes. Identified instruments (patient
  surveys, recognition) link respondents normally.

**Derived side**
- `feedback_signal` — normalised analytics grain (one row per scored
  dimension) with AI-attached sentiment + theme tags; also ingests
  *implicit* signals (grievance texts, Aria call sentiment) with a
  `source` discriminator — Medallia's "signals" model.
- `experience_score` — pre-aggregated period scores per subject
  (ward/dept/doctor/branch × metric × month) so dashboards don't scan raw
  responses; k-anonymity flag computed at aggregation time.
- `recovery_item` — closed-loop work item; for patient detractors this
  *is* a grievance ticket (reuse, don't duplicate) with a link back to
  the originating response.

### 3.2 How data links across departments and users

- **Department is the hub.** Every subject resolves to a department
  (doctor → specialty department, ward → owning department, employee →
  `Employee.department_id`), so patient scores, staff pulse, ops
  scorecards, and doctor flags all pivot on the same dimension — this is
  what makes the Layer-2 correlation views possible.
- **Episode links make feedback actionable.** A bad IPD score is
  traceable (by authorised roles) to admission → ward → shift roster →
  on-duty staff, enabling root-cause without exposing that chain in
  general dashboards.
- **The service-relationship graph is shared** between the employee
  scorecards, doctor ops flags, and 360 auto-rater selection — one
  editable source of truth for "who serves whom".
- **Score comparability**: one canonical 1–5 scale + NPS across all
  populations; the 360 scale matches the existing appraisal scale so HR
  can juxtapose them without conversion.

### 3.3 Compliance, privacy, and platform-rule alignment

- **DPDP:** feedback is a distinct consent purpose (timestamp + policy
  version); WhatsApp survey links carry no PHI; patient verbatims are
  PII-redacted before entering the analytics store; retention windows
  configurable, identity-vault purge on cycle close.
- **Audit:** every response write, recovery-item transition, and
  verbatim access from the command centre lands in `audit_logs`.
- **HITL (root rule #2):** automatic = scores, sentiment labels, theme
  tags (metadata). Gated = any AI-*written* narrative (360 synthesis,
  doctor digest narrative, leadership monthly summary) — drafted,
  pending, human accept/reject, exactly like the SOAP/appraisal drafts.
- **Portable ORM types only** (`sa.Uuid`, `sa.JSON`, `sa.String`,
  `sa.Float`) so SQLite tests keep working (root rule #5).
- **i18n parity:** the question bank stores en+hi per item; a template
  cannot publish with a missing Hindi string (root rule #6).
- **RBAC:** new permission slugs for survey authoring, recovery-queue
  handling, and XM dashboards, following the existing role model.

---

## 4. Next Steps — phased development plan (awaiting approval)

Each phase is independently shippable and demo-able; later phases only
widen coverage, never rework earlier schema.

| Phase | Scope | Key deliverables |
|---|---|---|
| **0 — Foundation** | Shared engine core | Feedback schema (definition/collection/derived), question bank + template versioning, trigger-rule engine on APScheduler, invitation lifecycle, consent purpose, audit hooks, admin survey-builder (minimal), i18n-parity publish gate |
| **1 — Patient post-appointment** | First live loop, smallest surface | Appointment-completed trigger → micro-survey; patient-portal feedback card + WhatsApp deep link; NPS + detractor → grievance-queue recovery item; basic response dashboard |
| **2 — Patient OPD + IPD** | Journey intelligence | Journey-graph survey assembler, OPD + discharge instruments with context modules, adaptive drill-downs, frequency governor, "you said, we did" notification |
| **3 — Employee ops + pulse** | Cross-departmental system | Service-relationship graph + admin editor, department scorecards, event-embedded micro-ratings (housekeeping first), fortnightly pulse + eNPS with k-anonymity query layer, recognition feed |
| **4 — 360 + doctor flows** | Individual-subject feedback | 360 component on `AppraisalCycle` (nomination → approval → collection → HITL synthesis), doctor ops-flag affordance, doctor peer review lanes, doctor monthly digest |
| **5 — Command centre** | Leadership XM | Analytics-portal XM section: executive overview, correlation heatmap + key-driver analysis, friction map, drill-downs with redaction/thresholds, closed-loop SLA queue, implicit-signal ingestion (grievance/Aria sentiment) |

Cross-phase engineering notes: each phase = migrations + routers/services
+ portal pages per repo scaffolds (`/add-endpoint`, `/add-portal-page`),
tests on SQLite, and a `docs/domains/feedback.md` ownership entry;
subsystem-spanning phases get an in-chat plan first per root rule #8.

**Open questions for you before Phase 0 starts**

1. Should WhatsApp survey delivery ship in Phase 1, or portal-only first
   (WhatsApp outbound queue exists, but template approval for survey
   messages on the WABA may take lead time)?
2. Detractor recovery: reuse the grievance queue (recommended above) or
   a separate service-recovery queue with its own SLA config?
3. 360 anonymity thresholds: are n ≥ 3 (peer) / n ≥ 5 (upward) acceptable
   to HR policy, and who owns the threshold config?
4. Doctor digests: monthly cadence and medical-director pre-screen of
   detractor verbatims — confirm with clinical governance.
5. Branch rollout: all three cities at once, or pilot one branch per
   phase?
