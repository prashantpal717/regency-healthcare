"""Tests for teleconsult_slot_service — the Teleconsult mirror of
opd_session_service (M19.9 schedule fix).

Covers materialisation from a recurring weekly rule, idempotency on
re-run, CANCEL_ALL/ADD_WINDOW overrides, and that a booked/blocked slot
outside every declared window is preserved rather than deleted.
"""

from __future__ import annotations

from datetime import date, time, timedelta

import pytest
from sqlalchemy import select

from app.models.doctor_availability import (
    AvailabilityMode,
    AvailabilityOverride,
    AvailabilityOverrideAction,
    DoctorAvailability,
)
from app.models.slot import Slot
from app.services import teleconsult_slot_service


@pytest.fixture
async def tele_rule(db, doctor):
    today = date.today()
    rule = DoctorAvailability(
        doctor_id=doctor.id, weekday=today.weekday(), mode=AvailabilityMode.TELECONSULT,
        start_time=time(16, 0), end_time=time(17, 0), slot_duration_minutes=15,
    )
    db.add(rule)
    await db.commit()
    return rule


async def test_materialise_all_creates_slots_and_is_idempotent(db, doctor, tele_rule):
    created, removed = await teleconsult_slot_service.materialise_all_teleconsult(db, days=1)
    assert created == 4  # 16:00-17:00 @ 15-min = 4 slots
    assert removed == 0

    slots = (
        await db.execute(select(Slot).where(Slot.doctor_id == doctor.id))
    ).scalars().all()
    assert len(slots) == 4
    assert all(s.mode == AvailabilityMode.TELECONSULT for s in slots)

    created_again, removed_again = await teleconsult_slot_service.materialise_all_teleconsult(
        db, days=1
    )
    assert created_again == 0
    assert removed_again == 0


async def test_ensure_teleconsult_materialised_for_one_doctor(db, doctor, tele_rule):
    today = date.today()
    created, removed = await teleconsult_slot_service.ensure_teleconsult_materialised(
        doctor.id, today, today, db
    )
    assert created == 4
    assert removed == 0


async def test_cancel_all_override_suppresses_the_day(db, doctor, tele_rule):
    today = date.today()
    db.add(
        AvailabilityOverride(
            doctor_id=doctor.id, override_date=today,
            action=AvailabilityOverrideAction.CANCEL_ALL,
        )
    )
    await db.commit()

    created, _removed = await teleconsult_slot_service.ensure_teleconsult_materialised(
        doctor.id, today, today, db
    )
    assert created == 0
    slots = (
        await db.execute(select(Slot).where(Slot.doctor_id == doctor.id))
    ).scalars().all()
    assert slots == []


async def test_add_window_override_creates_slots_without_a_recurring_rule(db, doctor):
    tomorrow = date.today() + timedelta(days=1)
    db.add(
        AvailabilityOverride(
            doctor_id=doctor.id, override_date=tomorrow,
            action=AvailabilityOverrideAction.ADD_WINDOW,
            mode=AvailabilityMode.TELECONSULT,
            start_time=time(20, 0), end_time=time(20, 30), slot_duration_minutes=10,
        )
    )
    await db.commit()

    created, _removed = await teleconsult_slot_service.ensure_teleconsult_materialised(
        doctor.id, tomorrow, tomorrow, db
    )
    assert created == 3  # 20:00-20:30 @ 10-min = 3 slots


async def test_booked_slot_outside_declared_window_is_preserved(db, doctor, tele_rule):
    today = date.today()
    # A booked slot at 09:00 — outside the 16:00-17:00 rule window.
    booked = Slot(
        doctor_id=doctor.id, date=today, start_time=time(9, 0), end_time=time(9, 15),
        is_booked=True, mode=AvailabilityMode.TELECONSULT,
    )
    db.add(booked)
    await db.commit()

    await teleconsult_slot_service.ensure_teleconsult_materialised(doctor.id, today, today, db)

    survivor = await db.get(Slot, booked.id)
    assert survivor is not None
