"""Tests for opd_session_service — materialising OpdSession rows from a
doctor's recurring OPD availability + date-specific overrides (M19.9 Phase 2B).

Mirrors teleconsult_slot_service's test shape: creation + idempotency,
CANCEL_ALL suppression, ADD_WINDOW extra sessions, and the reconcile pass
that closes orphaned empty sessions when a doctor edits their availability.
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
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.services import opd_session_service


@pytest.fixture
async def opd_rule(db, doctor):
    today = date.today()
    rule = DoctorAvailability(
        doctor_id=doctor.id, weekday=today.weekday(), mode=AvailabilityMode.OPD,
        start_time=time(9, 0), end_time=time(13, 0), max_capacity=30,
    )
    db.add(rule)
    await db.commit()
    return rule


@pytest.mark.asyncio
async def test_ensure_sessions_materialised_creates_and_is_idempotent(db, doctor, opd_rule):
    today = date.today()
    created = await opd_session_service.ensure_sessions_materialised(doctor.id, today, today, db)
    assert created == 1

    sessions = (
        await db.execute(select(OpdSession).where(OpdSession.doctor_id == doctor.id))
    ).scalars().all()
    assert len(sessions) == 1
    assert sessions[0].max_capacity == 30

    created_again = await opd_session_service.ensure_sessions_materialised(
        doctor.id, today, today, db
    )
    assert created_again == 0


@pytest.mark.asyncio
async def test_materialise_all_sweeps_every_doctor(db, doctor, opd_rule):
    total = await opd_session_service.materialise_all(db, days=0)
    assert total == 1


@pytest.mark.asyncio
async def test_cancel_all_override_suppresses_the_day(db, doctor, opd_rule):
    today = date.today()
    db.add(
        AvailabilityOverride(
            doctor_id=doctor.id, override_date=today,
            action=AvailabilityOverrideAction.CANCEL_ALL,
        )
    )
    await db.commit()

    created = await opd_session_service.ensure_sessions_materialised(doctor.id, today, today, db)
    assert created == 0
    sessions = (
        await db.execute(select(OpdSession).where(OpdSession.doctor_id == doctor.id))
    ).scalars().all()
    assert sessions == []


@pytest.mark.asyncio
async def test_cancel_all_closes_existing_empty_scheduled_session(db, doctor, opd_rule):
    today = date.today()
    await opd_session_service.ensure_sessions_materialised(doctor.id, today, today, db)

    db.add(
        AvailabilityOverride(
            doctor_id=doctor.id, override_date=today,
            action=AvailabilityOverrideAction.CANCEL_ALL,
        )
    )
    await db.commit()

    await opd_session_service.ensure_sessions_materialised(doctor.id, today, today, db)
    session = (
        await db.execute(select(OpdSession).where(OpdSession.doctor_id == doctor.id))
    ).scalars().one()
    assert session.status == OpdSessionStatus.CLOSED


@pytest.mark.asyncio
async def test_add_window_override_creates_extra_session(db, doctor):
    tomorrow = date.today() + timedelta(days=1)
    db.add(
        AvailabilityOverride(
            doctor_id=doctor.id, override_date=tomorrow,
            action=AvailabilityOverrideAction.ADD_WINDOW,
            mode=AvailabilityMode.OPD,
            start_time=time(18, 0), end_time=time(19, 0), max_capacity=10,
        )
    )
    await db.commit()

    created = await opd_session_service.ensure_sessions_materialised(
        doctor.id, tomorrow, tomorrow, db
    )
    assert created == 1


@pytest.mark.asyncio
async def test_reconcile_closes_orphaned_empty_session_after_rule_removed(db, doctor, opd_rule):
    today = date.today()
    await opd_session_service.ensure_sessions_materialised(doctor.id, today, today, db)

    opd_rule.is_active = False
    await db.commit()

    await opd_session_service.ensure_sessions_materialised(doctor.id, today, today, db)
    session = (
        await db.execute(select(OpdSession).where(OpdSession.doctor_id == doctor.id))
    ).scalars().one()
    assert session.status == OpdSessionStatus.CLOSED


@pytest.mark.asyncio
async def test_session_with_tokens_issued_is_never_closed_by_cancel_all(db, doctor, opd_rule):
    today = date.today()
    await opd_session_service.ensure_sessions_materialised(doctor.id, today, today, db)
    session = (
        await db.execute(select(OpdSession).where(OpdSession.doctor_id == doctor.id))
    ).scalars().one()
    session.tokens_issued = 3
    await db.commit()

    db.add(
        AvailabilityOverride(
            doctor_id=doctor.id, override_date=today,
            action=AvailabilityOverrideAction.CANCEL_ALL,
        )
    )
    await db.commit()

    await opd_session_service.ensure_sessions_materialised(doctor.id, today, today, db)
    refreshed = await db.get(OpdSession, session.id)
    assert refreshed.status == OpdSessionStatus.SCHEDULED
