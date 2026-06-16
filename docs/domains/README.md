# Domain Indexes (Layer 2)

Thin, per-domain routing tables — **not** prose. Each file answers "who
owns what" for one domain (routers · services · models · frontend ·
deep docs) so Claude and new developers can locate code fast without
loading a 6–40 KB design doc. These are indexes; the depth lives in the
linked Layer-3 docs.

| Domain | Index | One-line scope |
|---|---|---|
| Patient | [`patient.md`](./patient.md) | Patient portal, profile, caregiver subsystem |
| Doctor | [`doctor.md`](./doctor.md) | Doctor portal, availability, live OPD queue |
| Appointment | [`appointment.md`](./appointment.md) | Dual-mode (OPD token + Teleconsult slot) booking |
| Billing | [`billing.md`](./billing.md) | Paise ledger, tariffs, IPD, TPA claims |
| Pharmacy | [`pharmacy.md`](./pharmacy.md) | 3-lane queue, FEFO, dispensing, inventory |
| Pathology | [`pathology.md`](./pathology.md) | Lab orders, QC, NABL, histopath |
| Blood Bank | [`blood_bank.md`](./blood_bank.md) | Donors, screening HITL, inventory, transfusion loop, camps |
| EMR | [`emr.md`](./emr.md) | Encounters, SOAP notes, records, reports |
| AI | [`ai.md`](./ai.md) | Aria, clinical AI, health insights, lab interpretation |
| Auth | [`auth.md`](./auth.md) | JWT, OTP, roles, consent/audit middleware |
| Notifications | [`notifications.md`](./notifications.md) | Multi-channel notifications |

> Keep these accurate against code. When a domain gains a router/service/
> model/page, update its index here (the `/doc-feature` flow routes here).
