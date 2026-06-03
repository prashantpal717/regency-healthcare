"""Package models — fixed-price service bundles (Epic E5).

A :class:`Package` is a single priced bundle (maternity, surgery, health
check, …). Applying it to a billing account posts one fixed-price charge.
:class:`PackageItem` rows document the inclusions (informational for MVP).

Money is integer **paise** (E1); ``tenant_id`` defaulted (decision #1).
"""

from __future__ import annotations

import enum
import uuid

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Uuid
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin
from app.models.billing_catalog import DEFAULT_TENANT_ID


class PackageCategory(str, enum.Enum):
    maternity = "maternity"
    surgery = "surgery"
    health_check = "health_check"
    other = "other"


class Package(Base, TimestampMixin):
    __tablename__ = "packages"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), default=DEFAULT_TENANT_ID, nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, index=True)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_hi: Mapped[str | None] = mapped_column(String(160), nullable=True)
    category: Mapped[PackageCategory] = mapped_column(
        SAEnum(PackageCategory, name="packagecategory", native_enum=False), nullable=False
    )
    price_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    gst_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_taxable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PackageItem(Base, TimestampMixin):
    __tablename__ = "package_items"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), default=DEFAULT_TENANT_ID, nullable=False
    )
    package_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("packages.id"), nullable=False, index=True
    )
    tariff_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("tariffs.id"), nullable=True
    )
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
