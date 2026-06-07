"""Pydantic schemas for payroll (HR programme S3).

Monetary fields are integer **paise** on the wire (rupee formatting happens
at the UI edge), consistent with the billing programme.
"""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Salary structure ──────────────────────────────────────────────────
class SalaryComponentIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name_en: str = Field(min_length=1, max_length=80)
    name_hi: str | None = None
    component_type: str  # earning | deduction
    calc_type: str       # fixed | percent_of_basic | percent_of_ctc
    amount_paise: int = 0
    percent: float = 0
    is_taxable: bool = True
    sequence: int = 0


class SalaryComponentInfo(SalaryComponentIn):
    model_config = ConfigDict(from_attributes=True)

    id: UUID


class SalaryStructureCreate(BaseModel):
    employee_id: UUID
    name: str = "Default"
    ctc_monthly_paise: int = 0
    effective_from: date | None = None
    components: list[SalaryComponentIn] = []


class SalaryStructureInfo(BaseModel):
    id: UUID
    employee_id: UUID
    name: str
    ctc_monthly_paise: int
    effective_from: date | None = None
    is_active: bool
    components: list[SalaryComponentInfo] = []


# ── Payroll run ───────────────────────────────────────────────────────
class PayrollRunRequest(BaseModel):
    period_month: int = Field(ge=1, le=12)
    period_year: int = Field(ge=2000, le=2100)
    hospital_id: UUID | None = None


class PayrollRunInfo(BaseModel):
    id: UUID
    hospital_id: UUID | None = None
    period_month: int
    period_year: int
    status: str
    run_date: datetime | None = None
    gross_total_paise: int
    deductions_total_paise: int
    net_total_paise: int
    employee_count: int


# ── Payslip ───────────────────────────────────────────────────────────
class PayslipLine(BaseModel):
    code: str
    name_en: str
    name_hi: str | None = None
    amount_paise: int


class PayslipSummary(BaseModel):
    id: UUID
    payroll_run_id: UUID
    employee_id: UUID
    employee_name: str
    period_month: int
    period_year: int
    gross_paise: int
    deductions_paise: int
    net_paise: int
    paid_days: float
    lop_days: float


class PayslipDetail(PayslipSummary):
    total_calendar_days: int
    earnings: list[PayslipLine] = []
    deductions: list[PayslipLine] = []
    employer_contributions: list[PayslipLine] = []


# ── Statutory (S4) ────────────────────────────────────────────────────
class StatutoryLine(BaseModel):
    code: str
    name_en: str
    employee_paise: int
    employer_paise: int


class StatutorySummary(BaseModel):
    run_id: UUID
    period_month: int
    period_year: int
    employee_count: int
    items: list[StatutoryLine] = []


class StatutoryConfigInfo(BaseModel):
    id: UUID
    statute: str
    state: str | None = None
    label: str
    params: dict = {}
    effective_from: date
    is_active: bool


# ── TDS / Form 16 / 24Q (S4.1) ────────────────────────────────────────
class Form16Info(BaseModel):
    employee_id: UUID
    employee_name: str
    pan_masked: str | None = None
    financial_year: str
    tax_regime: str
    months: int
    gross_paise: int
    deductions_paise: int
    pf_paise: int
    tds_paise: int
    net_paise: int


class Form24QDeductee(BaseModel):
    employee_id: str
    employee_name: str
    tds_paise: int


class Form24QInfo(BaseModel):
    financial_year: str
    quarter: int
    total_tds_paise: int
    deductees: list[Form24QDeductee] = []
