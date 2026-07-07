# IPD MVP — Leadership Presentation Pack

> Audience: Regency Healthcare leadership (buy/no-buy decision on the
> platform + IPD build). Companion to the technical blueprint
> [`ipd-portal-design.md`](./ipd-portal-design.md) — this pack is the
> *pitch*: what to show, the value story, and prepared answers to the
> hard questions. Style precedent:
> [`employee-hr-erp-demo-runbook.md`](./runbooks/employee-hr-erp-demo-runbook.md).
>
> Author pass: 2026-07-02.

---

## 1. The one-slide story

**Regency already runs 15+ live portals on one platform** — patients,
doctors, nurses, pharmacy, lab, blood bank, billing/TPA, front desk, HR,
inventory, operations, AI voice — sharing one patient record, one audit
trail, one consent model, one bilingual design system. **The inpatient
journey is the last unowned mile.** Nurses chart it, billing bills it,
but nobody *operates* it: no admission pipeline, no bed economics, no
governed discharge.

**The IPD portal completes the loop.** One admission record travels:
Doctor advises → Front Desk admits (consent + deposit + TPA pre-auth) →
Nurse receives on the ward board → Billing accrues room rent
automatically → Pharmacy/Lab clear → Doctor signs an AI-drafted discharge
summary → Billing settles → gate pass → housekeeping turns the bed →
Operations sees occupancy in real time → the patient reads the summary in
their own portal. **Every arrow in that sentence already has a live
portal on one side of it.** That is the moat: not an IPD module, but an
IPD module *born connected*.

## 2. Why this matters in money (the CFO paragraph)

IPD is typically **55–65% of an Indian multi-speciality hospital's
revenue**. The three leaks this build closes:

1. **Room-rent leakage** — hand-posted bed charges miss transfers and
   class changes. Automated per-day accrual from the bed-assignment
   ledger posts every occupied midnight, at the right class rate.
2. **Discharge-day working capital** — discharge without billing
   clearance is revenue written off; discharge *delayed* by billing is a
   blocked bed (a General bed blocked one extra day ≈ one lost
   admission). The milestone checklist runs clearances in parallel from
   EDD-minus-1, not after the doctor says "go home".
3. **TPA denials** — pre-auth captured *inside* the admission wizard,
   linked to the live E6 claims engine, instead of a paper chase at
   discharge.

Plus capacity: occupancy %, ALOS and turnover TAT become live numbers on
the Operations dashboard instead of a morning register.

## 3. MVP demo — the 12-minute storyline

One patient, "Ramesh Kumar", travels the whole system. Each beat is a
portal switch — the *point* is the switching.

| # | Min | Portal | Beat |
|---|---|---|---|
| 1 | 0–1 | — | The one-slide story (§1); show the staff hub — 15 tiles, one design |
| 2 | 1–3 | **Doctor** | OPD encounter → "Advise admission" (urgency: urgent, ward: General). One click; the request is now in two queues |
| 3 | 3–6 | **Front Desk** | Request appears → Admit wizard: patient found (search), ward/class/bed picked from the live board, payer = TPA-cashless → pre-auth captured, attendant + **DPDP consent** recorded, ₹10,000 advance collected (existing billing flow), admission slip printed with `RGY-IPD-26-00001` |
| 4 | 6–7 | **Nurse** | Ramesh is already on the ward board — vitals, MAR, tasks all live (this portal exists today; zero new training) |
| 5 | 7–8 | **IPD command centre** | Occupancy tiles, his transfer to ICU (step-up) — old bed flips to *cleaning*, housekeeping task auto-dispatched, assignment history shows both stints |
| 6 | 8–10 | **Doctor** | Discharge initiated → **AI drafts the summary from the actual stay data** (diagnosis, vitals trend, meds given, labs) → doctor edits and **signs — nothing exists until a human accepts** |
| 7 | 10–11 | **Billing → gate pass** | Room rent for both bed classes accrued automatically per day; TPA settlement recorded; clearance turns green; Front Desk prints the gate pass; bed → cleaning → vacant |
| 8 | 11–12 | **Patient portal + Operations** | Ramesh sees his signed summary on his phone (Hindi toggle!); Operations occupancy tile ticks down. Close: "every portal you just saw is already live except the fuchsia one" |

Demo insurance: MSW mock mode + seeded data make every beat replayable
offline; rehearse the portal-switch order, not the clicks.

## 4. The interconnection map (print as a slide)

```
                 ┌────────── Doctor ──────────┐
        advise admission              sign AI summary (HITL)
                 ▼                            ▲
 Front Desk ─ admit wizard ──► ADMISSION ◄── discharge machine
  (consent+deposit+pre-auth)      │  ▲          │ clearances
                 ▲                │  │          ├─► Nursing (nurse portal)
   bed enquiry / gate pass        │  │          ├─► Pharmacy (returns)
                                  │  │          ├─► Lab (pending results)
 Nurse portal ◄── ward board ─────┘  │          └─► Billing (final bill / TPA)
 (vitals·MAR·SBAR — live today)      │
                                     │ bed_assignments ledger
 Housekeeping ◄─ turnover tasks ─────┤
 Billing      ◄─ nightly room-rent ──┤
 Operations   ◄─ census/occupancy ───┤
 Patient app  ◄─ my-admission card ──┘        WhatsApp ► attendant updates
```

Single source of truth: the admission + its bed-assignment ledger. No
portal keeps a copy; every portal keeps a lens.

## 5. Tough-question bank

### A. Business & buy/no-buy

**Q1. Why build when we can buy an HIS (KareXpert, Medixcel, even Epic)?**
Buying an IPD module means buying a *second platform*: second patient
master, second login, second audit trail, and interface projects to sync
it with our 15 live portals — the integration alone typically exceeds the
build. Our audited codebase already contains ~70% of what an HIS charges
for (ADT tables, IPD billing with packages and TPA claims, nurse
charting, consent + audit middleware, bilingual UI). We are building the
remaining 30% — the operational workflows — on our own spine. Epic-class
systems start at crores per year and do not ship Hindi ward operations or
DPDP-native consent.

**Q2. What exactly is new vs. already built?** Already live: nurse IPD
charting (P0–P4), IPD billing/packages/TPA (E1–E6), the bed/admission
data core, front desk OPD, and the shared design system. New: admission
pipeline, bed economics (classes + assignment ledger + auto-accrual),
governed discharge with AI summary, housekeeping, IPD command centre,
and the Front Desk admission desk. See design doc §2.

**Q3. What does it cost / how long?** Four phases, ~9–11 weeks of
development to pilot (design §5–§8): 1 week discovery close-out, 3–4
weeks core build, 3–4 weeks integration layer, 2 weeks hardening + a
2-week Kanpur pilot. No new licences: the stack (FastAPI/Next.js/
Postgres/Redis) is what the 15 live portals already run on.

**Q4. What's the ROI claim we can defend?** We commit to *measured*
pilot KPIs rather than projected rupees: (a) room-rent lines posted
automatically vs. manual register (target 100% of occupied bed-days),
(b) discharge TAT from "doctor initiates" to gate pass, (c) bed turnover
TAT, (d) occupancy accuracy vs. the manual midnight census. Two weeks of
pilot data converts these into a rupee figure per hospital honestly.

**Q5. What happens to this asset if the vendor/team disappears?**
Regency owns the code, the data (standard Postgres), and the docs — this
plan, the architecture maps, and a 70%-coverage test suite are in the
repository. No per-bed or per-user licence ever.

### B. Clinical safety & AI

**Q6. AI writing discharge summaries — who is liable?** The doctor,
exactly as today — and the system enforces it. Platform hard rule: **no
AI output is ever auto-saved**. The draft streams from the stay's actual
structured data, the doctor edits and signs, and only the signed text
exists as a record. Same human-in-the-loop gate already running in
production for SOAP notes and nurse SBAR handovers. Every sign-off is
attributable and timestamped in the append-only audit log.

**Q7. What if the AI hallucinates a medication or lab value?** The draft
is grounded in the admission's own MAR/vitals/lab rows (retrieval, not
memory), the source panel is shown beside the draft for line-by-line
verification, and the signing doctor is the gate. Worst case equals
today's worst case — a human writing from memory — with a better paper
trail.

**Q8. Can a patient be discharged with an unpaid bill or pending
critical result?** Not through the normal path: billing and lab
clearances are hard gates before the gate pass. Emergency/LAMA overrides
exist (clinical reality) but require a reason and are audit-logged with
the overriding user.

### C. Compliance & security

**Q9. DPDP Act — are we compliant?** Consent is captured at admission
with timestamp + policy version (the platform's existing consent
plumbing); every mutation on patient data writes to the append-only
`audit_logs`; attendant PII is minimised to name/relation/phone;
WhatsApp updates go only to consented numbers. This is the same
architecture already carrying the live portals — see
[`compliance.md`](./compliance.md).

**Q10. Who can admit/discharge? What stops a ward boy from doing it?**
Role-based JWT guards per action: doctors advise and sign summaries,
coordinators/front desk admit, nurses clear nursing items, billing
clears bills, housekeeping only flips turnover tasks. *Candour note:*
the Phase-0 demo endpoints were deliberately open for demo purposes;
role-gating them is a named, non-negotiable pre-condition of Phase 2
(design G13) — it is in the plan because we audited ourselves.

**Q11. NABH?** The discharge summary follows the NABH medical-record
section set (design D3); admission/discharge registers, consent records
and audit trails are exportable — the same evidence pattern the HR
portal already implements for NABH HRM.

### D. Operations & adoption

**Q12. Our nurses barely finished learning the nurse portal. More
training?** Nurses learn almost nothing new — their portal keeps its
exact workflows and simply shows admissions that now arrive through a
real pipeline. Training lands on ~4–6 admission-desk/front-desk staff
per hospital (one wizard) and doctors (two buttons: advise admission,
sign summary). The shared design system means every screen behaves like
the portals staff already use — same shell, same search, same Hindi
toggle.

**Q13. What if the internet/system goes down mid-admission?** Same
posture as the live billing and pharmacy portals: local server
deployment option, and the paper fallback is re-entered afterwards —
the admission wizard takes a backdated `admitted_at`. The pilot runs
dual (register + system) for two weeks precisely to build trust before
the register retires.

**Q14. Ward staff will game bed status.** The ledger makes gaming
visible: every status flip is attributed and timestamped, turnover TAT
is a per-ward KPI on the command centre, and housekeeping completion —
not a nurse's memory — is what returns a bed to bookable.

**Q15. Why pilot in Kanpur, and what's the rollback?** Kanpur has the
admission volume to stress the flow and the senior staff to critique
it. Rollback is clean: the IPD portal writes to its own tables plus the
existing admission spine; switching it off returns you exactly to
today's nurse-portal + manual-register operation. The accrual job is
per-hospital flagged, so billing automation only turns on where the bed
map is verified.

### E. Technical

**Q16. Will this destabilise the live portals?** The build extends the
admission tables additively (new columns nullable/defaulted, new
tables); nurse endpoints are untouched in Phase 2 and covered by
regression tests; the room-rent job is off until enabled per hospital.
Platform hard rule 1 (existing-feature safety) plus the coverage gate
guard every merge. Highest-risk seam — double-posting room rent — has a
named mitigation: manual posting locks when the accrual flag turns on,
with a reconciliation report during pilot.

**Q17. Can it scale to more hospitals / can we sell it?** Everything is
hospital-scoped by design (`hospital_id` on wards, tariffs, flags,
queues); adding a hospital is data + flags, not code. The same property
is what would make a multi-tenant SaaS play possible later.

**Q18. ABDM / government integration?** Deliberately deferred (design
D7) — but the bed-assignment event ledger maps 1:1 to HL7-ADT / FHIR
Encounter semantics, so ABDM linkage is an adapter, not a rebuild, when
it becomes a priority.

## 6. Honest-weaknesses slide (pre-empt, don't defend)

Say these before they're asked; it converts sceptics:

1. **Demo endpoints are currently open** — role-gating is Phase 2's
   first task, found in our own audit (G13).
2. **Real bed maps and rate cards are placeholders** until each
   hospital supplies them (D1/D2) — the mechanism is built, the data is
   theirs to give.
3. **OT is deliberately thin** — a booking slate, not an OT management
   system; the full OT/CSSD portal is a separate roadmap item (D8).
4. **The ROI number arrives after the pilot**, not before — we present
   measurement design, not spreadsheet fiction.

## 7. The ask

1. Approve the 4-phase build (design §5–§8) with the Kanpur 2-ward pilot.
2. Nominate one **operations owner per hospital** for bed maps + rate
   cards (D1/D2, needed by end of Phase 1).
3. Provide the current **paper discharge-summary + gate-pass formats**
   for print-layout parity (D3).
4. Confirm the **TPA list** for the pre-auth dropdown (D4).

---

*Owner: product. Technical source of truth stays
[`ipd-portal-design.md`](./ipd-portal-design.md) — if the two disagree,
the design doc wins and this pack gets updated.*
