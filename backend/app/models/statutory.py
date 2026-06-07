"""Statutory configuration model (HR programme S4 — statutory compliance).

The single source of truth for Indian payroll statutory parameters — PF,
ESIC, Professional Tax, Labour Welfare Fund, and TDS — stored as
**effective-dated, table-driven** rows so rates/slabs are *data*, never
hard-coded. PT and LWF are state-specific (``state`` set); PF/ESIC/TDS are
central (``state`` null).

⚠️ Rates in seed data are widely-cited defaults and MUST be verified against
the primary government portals (EPFO / ESIC / state PT & LWF / Income-Tax)
before production use — several changed in 2024–2026. Note: Uttar Pradesh
(Regency's three cities) currently levies **no Professional Tax**.
See ``docs/employee-hr-erp-portal-design.md`` §6.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import Any

from sqlalchemy import JSON, Boolean, Date, String, Uuid
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class Statute(str, enum.Enum):
    pf = "pf"        # Provident Fund (EPFO)
    esic = "esic"    # Employees' State Insurance
    pt = "pt"        # Professional Tax (state)
    lwf = "lwf"      # Labour Welfare Fund (state)
    tds = "tds"      # Income-tax TDS on salary


class StatutoryConfig(Base, TimestampMixin):
    """One effective-dated parameter set for a statute (optionally per state).

    ``params`` shape by statute (all money in **paise**):
      * pf:   ``{employee_pct, employer_pct, wage_ceiling_paise}``
      * esic: ``{employee_pct, employer_pct, wage_ceiling_paise}``
      * pt:   ``{slabs: [{upto_paise, amount_paise}, ...]}`` (monthly gross)
      * lwf:  ``{employee_paise, employer_paise, months: [6, 12]}``
      * tds:  ``{enabled: false}`` (full computation deferred to S4.1)
    """

    __tablename__ = "statutory_configs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    statute: Mapped[Statute] = mapped_column(
        SAEnum(Statute, name="statute", native_enum=False), nullable=False, index=True
    )
    # Null = central (PF/ESIC/TDS). Set for state statutes (PT/LWF).
    state: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, server_default="{}", nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
