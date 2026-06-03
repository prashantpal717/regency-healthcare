"""Billing core service package.

Houses the consolidated billing logic (money handling, and — as the
Billing & Payments programme lands — tariff/account/invoice/payment/
claim services). See ``docs/billing-payments-portal-design.md``.

Epic E1 (this slice) introduces only :mod:`app.services.billing.money`,
the single source of truth for the money invariant: **all monetary
values are integer paise**.
"""
