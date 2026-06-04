# Domain: Billing & Finance

Financial backbone. Money is **integer paise** end-to-end; clinical/ops modules post charges to a billing account, billing owns the invoice. Programme E1–E6.

| Layer | Owns |
|---|---|
| Routers | `billing.py` (legacy patient invoice view) · `billing_config.py` (E2 tariffs/payers) · `billing_portal.py` (E3–E5 desk + IPD) · `billing_claims.py` (E6 TPA claims) |
| Services | `billing/money.py` · `billing/tariff_service.py` · `billing/account_service.py` · `billing/portal_service.py` · `billing/package_service.py` · `billing/claim_service.py` |
| Models | `billing_account.py` · `billing_catalog.py` · `invoice.py` · `package.py` · `insurance_claim.py` |
| Migrations | `0016` paise · `0017` tariff master · `0018` accounts/charges · `0019` IPD/packages · `0020` insurance claims |
| Frontend | `app/(admin)/billing/**` (config · dashboard · accounts · day-close · claims) |
| API client | `billingApi` · `billingConfigApi` · `billingPortalApi` · `billingClaimsApi` |

**Key contracts**
- Money is integer paise; render with `formatINR`/`formatRupees`, never `toFixed` on raw paise.
- Roles: config `admin`/`finance`; desk + claims `cashier`/`billing_exec`/`finance`/`admin`.
- Claim lifecycle: eligibility → preauth → submitted → queried → approved → settled\|denied (NHCX-shaped).

**Deep docs:** [`billing-payments-portal-design.md`](../billing-payments-portal-design.md) · [`features_delivered.md §1.22`](../features_delivered.md).
