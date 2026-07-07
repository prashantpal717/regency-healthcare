# Domain: Inventory (general supply chain)

General (non-drug) hospital supply chain, Phases 1–6: item/vendor masters,
GRN, indents/FEFO transfers, cycle counts, requisitions/POs/returns,
compliance registers (expiry · recall · cold-chain · controlled), analytics
+ AI demand forecast (HITL). **Drug stock is owned by Pharmacy** — never
read/write `drug_master` / `inventory_batches` from here.

| Layer | Owns |
|---|---|
| Router | `inventory_portal.py` (`/api/inventory/*`) |
| Services | `inventory_portal` · `inventory_procurement` · `inventory_movement` · `inventory_purchasing` · `inventory_compliance` · `inventory_analytics` · `inventory_forecast` |
| Models | `models/inventory_portal.py` (`inventory_items` · `inventory_stores` · `inventory_supply_batches`) |
| Frontend | `frontend/app/(admin)/inventory/**` (see its `CLAUDE.md` for the 16-page map) |
| Migrations | `0054–0059` |

**Key contracts**
- Separation of duties server-side: receiving ≠ PO approval ≠ payment.
- AI forecast Accept raises a *draft* requisition — never auto-orders.
- Money in integer paise; roles `inventory_manager` / `store_keeper` /
  `procurement_officer` / `admin`.

**Deep docs:** [`frontend/app/(admin)/inventory/CLAUDE.md`](../../frontend/app/(admin)/inventory/CLAUDE.md) ·
[`backend/ARCHITECTURE.md §15`](../../backend/ARCHITECTURE.md).
