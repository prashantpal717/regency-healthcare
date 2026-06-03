"""Package service — fixed-price bundles + applying them to accounts (E5).

Vendor-agnostic; money is integer paise. Applying a package posts one
fixed-price charge (category ``package``) to the account.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing_account import BillingAccount, ChargeSource
from app.models.invoice import LineItemCategory
from app.models.package import Package, PackageCategory, PackageItem
from app.services.billing import account_service

log = structlog.get_logger()


class PackageError(ValueError):
    """Raised for package validation failures (duplicate code, bad enum)."""


def _coerce_category(value: str) -> PackageCategory:
    try:
        return PackageCategory(value)
    except ValueError as exc:
        raise PackageError(f"Invalid package category: {value!r}") from exc


async def list_packages(db: AsyncSession, *, active: bool | None = True) -> list[Package]:
    stmt = select(Package)
    if active is not None:
        stmt = stmt.where(Package.is_active == active)
    return list((await db.execute(stmt.order_by(Package.name_en))).scalars().all())


async def get_package(db: AsyncSession, package_id: UUID) -> dict[str, Any]:
    pkg = (
        await db.execute(select(Package).where(Package.id == package_id))
    ).scalar_one_or_none()
    if pkg is None:
        raise LookupError("Package not found")
    items = (
        await db.execute(select(PackageItem).where(PackageItem.package_id == package_id))
    ).scalars().all()
    return {
        "id": pkg.id, "code": pkg.code, "name_en": pkg.name_en, "name_hi": pkg.name_hi,
        "category": pkg.category.value, "price_paise": pkg.price_paise,
        "gst_rate": pkg.gst_rate, "is_taxable": pkg.is_taxable,
        "description": pkg.description, "is_active": pkg.is_active,
        "items": [
            {"id": i.id, "description": i.description, "quantity": i.quantity,
             "tariff_id": i.tariff_id}
            for i in items
        ],
    }


async def create_package(db: AsyncSession, data: dict[str, Any]) -> Package:
    code = data["code"]
    exists = (
        await db.execute(select(Package.id).where(Package.code == code))
    ).scalar_one_or_none()
    if exists is not None:
        raise PackageError(f"Code {code!r} is already in use.")
    pkg = Package(
        code=code,
        name_en=data["name_en"],
        name_hi=data.get("name_hi"),
        category=_coerce_category(data["category"]),
        price_paise=data["price_paise"],
        gst_rate=data.get("gst_rate", 0.0),
        is_taxable=data.get("is_taxable", False),
        description=data.get("description"),
        is_active=data.get("is_active", True),
    )
    db.add(pkg)
    await db.commit()
    await db.refresh(pkg)
    log.info("billing_package_created", package_id=str(pkg.id), code=pkg.code)
    return pkg


async def apply_package(
    db: AsyncSession,
    account: BillingAccount,
    package_id: UUID,
    *,
    posted_by: UUID | None = None,
) -> dict[str, Any]:
    """Post a package's fixed price to an account as a single charge."""
    pkg = (
        await db.execute(select(Package).where(Package.id == package_id))
    ).scalar_one_or_none()
    if pkg is None:
        raise LookupError("Package not found")
    if not pkg.is_active:
        raise PackageError("This package is inactive.")

    await account_service.post_charge(
        db, account,
        source=ChargeSource.manual,
        category=LineItemCategory.other,
        description=f"Package — {pkg.name_en}",
        description_hi=f"पैकेज — {pkg.name_hi}" if pkg.name_hi else None,
        quantity=1,
        unit_price_paise=int(pkg.price_paise),
        gst_rate=pkg.gst_rate,
        is_taxable=pkg.is_taxable,
        posted_by=posted_by,
    )
    await db.commit()
    log.info("billing_package_applied", account_id=str(account.id), package_id=str(package_id))
    return await account_service.account_summary(db, account.id)
