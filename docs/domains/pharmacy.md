# Domain: Pharmacy

3-lane priority queue + validation + guided dispensing + FEFO inventory + emergency + substitution + token display + audit (MVP B1–B4).

| Layer | Owns |
|---|---|
| Routers | `pharmacy.py` (`/api/pharmacy`) · `prescriptions.py` (`/api/prescriptions`) |
| Services | `pharmacy_service.py` (~1800 LOC: queue, FEFO, state machine, invoice, token, tracking, emergency, inventory, substitution, audit) · `pharmacy_validation.py` (6-check pipeline) · `prescription_service.py` |
| Models | `drug.py` (DrugMaster, DrugInteraction) · `inventory.py` (InventoryBatch) · `pharmacy.py` (Counter, Token, Substitution, PurchaseRequest) · `prescription.py` |
| Migration | `0011` pharmacy MVP tables |
| Frontend | `(admin)/pharmacy/*` (main · dispense · counter-display · audit) · `(portal)/pharmacy-orders/[id]` · `components/pharmacy/*` |
| API client | `pharmacyMvpApi` (+ `Inventory`/`Substitution`/`Display`/`Audit`) · `pharmacyPortalApi` |

**Key contracts**
- FEFO picker uses `.scalars().first()` (multiple brands per generic — never `scalar_one_or_none`).
- Priority = `lane_base + elapsed//5 + patient_flag_bonus`; P1 emergency always first.
- AuditLog attribute is `metadata_` (DB column `metadata`).

**Deep docs:** [`backend/ARCHITECTURE.md §12`](../../backend/ARCHITECTURE.md) · [`frontend/ARCHITECTURE.md §12.5`](../../frontend/ARCHITECTURE.md) · [`features_delivered.md §1.16`](../features_delivered.md).
