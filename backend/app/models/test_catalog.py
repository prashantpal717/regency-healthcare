"""Lab test catalogue — the master of orderable tests and panels.

This is the lab portal's equivalent of :mod:`app.models.drug` (the pharmacy
drug catalogue): the priced, coded, reference-range-carrying source of
truth for everything a doctor can order from the lab.

What lives here
---------------

``TestCatalog``
    One row per orderable test *or* panel. A *panel* (``is_panel=True``,
    e.g. "Lipid Profile") expands at order time into its component tests
    via :class:`TestPanelItem`. Each test carries the department that runs
    it, the specimen/container it needs, its LOINC code, age/sex-aware
    reference ranges (stored as JSON), critical (panic) thresholds, the
    expected turnaround in minutes, and the ``tariff_id`` that prices it
    on the billing ledger (``charges.source = "lab"``).

``TestPanelItem``
    Panel → component-test mapping. A "Lipid Profile" panel row links to
    its analyte rows (Total Cholesterol, HDL, LDL, Triglycerides).

Money note: the catalogue itself stores no price. Pricing is resolved
through ``tariff_id`` → ``tariffs.base_price_paise`` (integer paise), so
there is a single source of truth for money (the billing programme's
invariant). A test with no tariff is informational / not separately
billed.
"""

from __future__ import annotations

import enum
import uuid
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin


class TestDepartment(str, enum.Enum):
    """The lab section that runs a test — drives worklist routing.

    Stored as VARCHAR (``native_enum=False``) so adding a department
    needs no migration.
    """

    haematology = "haematology"
    biochemistry = "biochemistry"
    microbiology = "microbiology"
    serology = "serology"
    histopathology = "histopathology"
    cytology = "cytology"
    molecular = "molecular"


class TestCatalog(Base, TimestampMixin):
    """An orderable test or panel."""

    __tablename__ = "test_catalog"
    __table_args__ = (
        UniqueConstraint("code", name="uq_test_catalog_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Lab-internal order code (e.g. "CBC", "LIPID"). Distinct from the
    # billing tariff code, which lives on the linked Tariff.
    code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    loinc_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    name_en: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    name_hi: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    department: Mapped[TestDepartment] = mapped_column(
        SAEnum(TestDepartment, name="testdepartment", native_enum=False),
        nullable=False,
        index=True,
    )

    # Specimen logistics. Null on panel rows — the components carry them.
    specimen_type: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    container_type: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    method: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    unit: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)

    # Age/sex-aware reference ranges, e.g.
    #   [{"sex": "M", "age_min": 18, "age_max": 65,
    #     "ref_low": 13.0, "ref_high": 17.0}, ...]
    # Empty list for qualitative / panel rows.
    reference_ranges: Mapped[list] = mapped_column(
        JSON, default=list, nullable=False
    )

    # Critical (panic) thresholds — deterministic safety signal, never
    # model-derived. Either may be null (one-sided panic).
    critical_low: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    critical_high: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Expected turnaround used to seed the order item's SLA timer.
    tat_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=120)

    # Billing bridge — resolves to tariffs.base_price_paise (integer paise).
    # Null = not separately billed (informational / bundled).
    tariff_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("tariffs.id"),
        nullable=True,
    )

    is_panel: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requires_fasting: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes_en: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    panel_items: Mapped[list[TestPanelItem]] = relationship(
        "TestPanelItem",
        back_populates="panel",
        foreign_keys="TestPanelItem.panel_id",
        lazy="noload",
    )


class TestPanelItem(Base, TimestampMixin):
    """Maps a panel row to one of its component test rows."""

    __tablename__ = "test_panel_items"
    __table_args__ = (
        UniqueConstraint("panel_id", "component_id", name="uq_test_panel_items_pair"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    panel_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("test_catalog.id"),
        nullable=False,
        index=True,
    )
    component_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("test_catalog.id"),
        nullable=False,
        index=True,
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    panel: Mapped[TestCatalog] = relationship(
        "TestCatalog",
        back_populates="panel_items",
        foreign_keys=[panel_id],
        lazy="noload",
    )
