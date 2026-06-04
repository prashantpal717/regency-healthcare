# ADR-0004: Store money as integer paise

- **Status:** Accepted
- **Date:** 2026-06-04 (back-filled, decision shipped in Billing E1)

## Context
Float currency columns accumulate rounding error. The billing programme
needs exact arithmetic across invoices, charges, payments, packages, and
claims.

## Decision
All money is stored as **integer paise** end-to-end (migration `0016`
converted invoice/line-item/payment columns `Float`→`Integer`). The UI
formats with `formatINR`/`formatRupees` at the edge only.

## Consequences
- Exact arithmetic; no `Float` for currency anywhere.
- Frontend must never call `Number(x).toFixed(2)` on a raw paise value.
- Enforced by: `services/billing/money.py`, `docs/domains/billing.md`,
  `billing-payments-portal-design.md`.
