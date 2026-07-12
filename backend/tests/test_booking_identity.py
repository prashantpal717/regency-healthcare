"""Tests for the booking-identity roster (M19.9-FIX6 + dependent fix).

Covers the bug where ``booking_identity.roster()`` only looked at
``Patient.user_id`` and missed dependents linked via an active
``CaregiverRelationship`` (those rows have ``Patient.user_id IS NULL`` — see
`.claude/rules/caregiver-context.md`). Both ``roster()`` (drives the "who is
this for?" dropdown) and ``resolve_online_patient()`` (validates the booking
itself) need to recognise those dependents.
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.caregiver import (
    CaregiverProfile,
    CaregiverRelationship,
    CaregiverRelationshipType,
    RelationshipStatus,
)
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.services import booking_identity

pytestmark = pytest.mark.asyncio


async def _make_caregiver_with_dependent(db: AsyncSession, phone: str) -> tuple[User, Patient]:
    user = User(mobile=phone, role=UserRole.patient, is_active=True)
    db.add(user)
    await db.flush()

    dependent = Patient(
        user_id=None,  # dependents have no login — linked via CaregiverRelationship
        full_name="Dependent Child",
        ai_health_score=75,
        ai_score_delta=0,
    )
    db.add(dependent)
    await db.flush()

    profile = CaregiverProfile(user_id=user.id)
    db.add(profile)
    await db.flush()

    rel = CaregiverRelationship(
        caregiver_profile_id=profile.id,
        dependent_patient_id=dependent.id,
        relationship_type=CaregiverRelationshipType.parent_of_minor.value,
        status=RelationshipStatus.active.value,
        consent_token=uuid.uuid4().hex,
    )
    db.add(rel)
    await db.commit()
    return user, dependent


async def test_roster_includes_active_caregiver_dependent(db: AsyncSession) -> None:
    phone = "9811100001"
    _user, dependent = await _make_caregiver_with_dependent(db, phone)

    entries = await booking_identity.roster(phone, db)

    assert any(e["id"] == str(dependent.id) and e["name"] == "Dependent Child" for e in entries)


async def test_roster_excludes_non_active_caregiver_dependent(db: AsyncSession) -> None:
    phone = "9811100002"
    user = User(mobile=phone, role=UserRole.patient, is_active=True)
    db.add(user)
    await db.flush()

    dependent = Patient(user_id=None, full_name="Pending Dependent",
                         ai_health_score=75, ai_score_delta=0)
    db.add(dependent)
    await db.flush()

    profile = CaregiverProfile(user_id=user.id)
    db.add(profile)
    await db.flush()

    rel = CaregiverRelationship(
        caregiver_profile_id=profile.id,
        dependent_patient_id=dependent.id,
        relationship_type=CaregiverRelationshipType.parent_of_minor.value,
        status=RelationshipStatus.pending_consent.value,
        consent_token=uuid.uuid4().hex,
    )
    db.add(rel)
    await db.commit()

    entries = await booking_identity.roster(phone, db)

    assert entries == []


async def test_resolve_online_patient_accepts_active_dependent(db: AsyncSession) -> None:
    phone = "9811100003"
    _user, dependent = await _make_caregiver_with_dependent(db, phone)

    resolved = await booking_identity.resolve_online_patient(
        db, phone=phone, patient_id=dependent.id,
        new_patient_name=None, new_patient_dob=None,
    )

    assert resolved.id == dependent.id


async def test_resolve_online_patient_rejects_unrelated_patient(db: AsyncSession) -> None:
    phone = "9811100004"
    await _make_caregiver_with_dependent(db, phone)

    other_user = User(mobile="9811199999", role=UserRole.patient, is_active=True)
    db.add(other_user)
    await db.flush()
    stranger = Patient(user_id=other_user.id, full_name="Stranger",
                        ai_health_score=75, ai_score_delta=0)
    db.add(stranger)
    await db.commit()

    with pytest.raises(ValueError):
        await booking_identity.resolve_online_patient(
            db, phone=phone, patient_id=stranger.id,
            new_patient_name=None, new_patient_dob=None,
        )
