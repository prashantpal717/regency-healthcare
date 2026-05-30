"""Pydantic schemas for the doctor availability editor (M19.9 Phase 2A).

Wire contract for ``/api/doctor/me/availability/*``. The mode-dependent
validation lives here so the router stays thin and the rules are enforced
before anything reaches the service:

- **OPD** → ``max_capacity`` required (≥ 1), ``slot_duration_minutes`` must
  be omitted. ``max_capacity`` is the doctor's binding decision on how many
  patients they'll screen = exactly that many bookable tokens.
- **TELECONSULT** → ``slot_duration_minutes`` required (≥ 5), ``max_capacity``
  must be omitted. The slot count is derived (window ÷ duration).

Times are wire-encoded as ``"HH:MM"`` strings (24-h) — the service parses
them to ``datetime.time``.
"""

from __future__ import annotations

import re
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _validate_hhmm(value: str, field: str) -> str:
    if not _TIME_RE.match(value):
        raise ValueError(f"{field} must be HH:MM (24-hour), got {value!r}")
    return value


# ── Weekly recurring rule ───────────────────────────────────────────


class AvailabilityRuleBase(BaseModel):
    """Common fields + mode-aware validation for a weekly availability window."""

    weekday: int = Field(..., ge=0, le=6, description="0=Mon … 6=Sun")
    mode: Literal["OPD", "TELECONSULT"]
    start_time: str = Field(..., description='"HH:MM" 24-hour')
    end_time: str = Field(..., description='"HH:MM" 24-hour')
    slot_duration_minutes: Optional[int] = Field(None, ge=5, le=120)
    max_capacity: Optional[int] = Field(None, ge=1, le=500)

    @model_validator(mode="after")
    def _validate_mode_fields(self) -> "AvailabilityRuleBase":
        _validate_hhmm(self.start_time, "start_time")
        _validate_hhmm(self.end_time, "end_time")
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")

        if self.mode == "OPD":
            if self.max_capacity is None:
                raise ValueError(
                    "OPD windows require max_capacity (the number of patients "
                    "you will screen = number of tokens issued)."
                )
            if self.slot_duration_minutes is not None:
                raise ValueError("OPD windows must not set slot_duration_minutes.")
        else:  # TELECONSULT
            if self.slot_duration_minutes is None:
                raise ValueError("Teleconsult windows require slot_duration_minutes.")
            if self.max_capacity is not None:
                raise ValueError("Teleconsult windows must not set max_capacity.")
        return self


class AvailabilityRuleCreate(AvailabilityRuleBase):
    """POST body for adding a weekly availability rule."""


class AvailabilityRuleUpdate(AvailabilityRuleBase):
    """PATCH body — same shape + validation as create (full replace)."""


class AvailabilityRuleDetail(BaseModel):
    """A weekly availability rule as returned to the doctor's editor."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    weekday: int
    mode: Literal["OPD", "TELECONSULT"]
    start_time: str
    end_time: str
    slot_duration_minutes: Optional[int] = None
    max_capacity: Optional[int] = None
    is_active: bool


# ── One-off overrides ───────────────────────────────────────────────


class AvailabilityOverrideCreate(BaseModel):
    """POST body for a date-specific override.

    ``CANCEL_ALL`` → only ``override_date`` + ``reason`` are used.
    ``ADD_WINDOW`` → the window fields (mode + times + capacity/duration)
    are required and follow the same OPD/Teleconsult invariants.
    """

    override_date: str = Field(..., description='ISO "YYYY-MM-DD"')
    action: Literal["CANCEL_ALL", "ADD_WINDOW"]
    mode: Optional[Literal["OPD", "TELECONSULT"]] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    slot_duration_minutes: Optional[int] = Field(None, ge=5, le=120)
    max_capacity: Optional[int] = Field(None, ge=1, le=500)
    reason: Optional[str] = Field(None, max_length=200)

    @model_validator(mode="after")
    def _validate(self) -> "AvailabilityOverrideCreate":
        if self.action == "ADD_WINDOW":
            missing = [
                f for f in ("mode", "start_time", "end_time")
                if getattr(self, f) is None
            ]
            if missing:
                raise ValueError(f"ADD_WINDOW requires: {', '.join(missing)}")
            _validate_hhmm(self.start_time, "start_time")   # type: ignore[arg-type]
            _validate_hhmm(self.end_time, "end_time")       # type: ignore[arg-type]
            if self.end_time <= self.start_time:            # type: ignore[operator]
                raise ValueError("end_time must be after start_time")
            if self.mode == "OPD" and self.max_capacity is None:
                raise ValueError("OPD override requires max_capacity.")
            if self.mode == "TELECONSULT" and self.slot_duration_minutes is None:
                raise ValueError("Teleconsult override requires slot_duration_minutes.")
        return self


class AvailabilityOverrideDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    override_date: str
    action: Literal["CANCEL_ALL", "ADD_WINDOW"]
    mode: Optional[Literal["OPD", "TELECONSULT"]] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    slot_duration_minutes: Optional[int] = None
    max_capacity: Optional[int] = None
    reason: Optional[str] = None


class AvailabilityListResponse(BaseModel):
    """GET response — the full weekly template + upcoming overrides."""
    rules: list[AvailabilityRuleDetail]
    overrides: list[AvailabilityOverrideDetail]
