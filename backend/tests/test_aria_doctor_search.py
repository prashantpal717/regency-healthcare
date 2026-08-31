"""Specialty matching for the shared Aria doctor search.

``aria_service.search_doctors_for_aria`` is the single doctor-picker used by
all three Aria channels — web chat (``POST /api/aria/booking/search``),
WhatsApp (``whatsapp_booking_service`` / ``whatsapp_aria_service``) and the
Aria-Voice sidecar — so a matching bug here reaches every patient.

It matched ``slug ILIKE '%term%'``, and "ne-UROLOGY" contains "urology". On a
live voice call (2026-08-31 08:59) a caller asked for a urologist, was offered
a neurologist first because he sorted earlier alphabetically, asked three
times what the doctor actually treats, and abandoned the booking.
"""

import pytest

from app.services import aria_service


@pytest.fixture
async def specialties(db):
    """Neurology + Urology: the pair whose slugs collide on a substring."""
    from app.models.specialty import Specialty

    rows = {}
    for i, (slug, en, hi) in enumerate(
        [
            ("neurology", "Neurology", "तंत्रिका रोग"),
            ("urology", "Urology", "मूत्र रोग"),
            ("neurosurgery", "Neurosurgery", "तंत्रिका शल्य"),
            ("general-medicine", "General Medicine", "सामान्य चिकित्सा"),
        ]
    ):
        s = Specialty(name_en=en, name_hi=hi, slug=slug, sort_order=i + 10)
        db.add(s)
        rows[slug] = s
    await db.flush()
    return rows


@pytest.fixture
async def doctors(db, specialties, hospital):
    """Names chosen so the WRONG specialty sorts first alphabetically —
    exactly the ordering that surfaced the bug on the live call."""
    from decimal import Decimal

    from app.models.doctor import Doctor

    made = {}
    for slug, name in [
        ("neurology", "Dr. Aaa Neuro"),
        ("urology", "Dr. Zzz Uro"),
        ("neurosurgery", "Dr. Mmm Neurosurg"),
        ("general-medicine", "Dr. Ggg General"),
    ]:
        d = Doctor(
            specialty_id=specialties[slug].id,
            hospital_id=hospital.id,
            full_name=name,
            qualification="MD",
            experience_years=5,
            photo_initials="XX",
            consultation_fee_inr=500,
            available_days=["Mon"],
            languages=["Hindi"],
            rating=Decimal("4.5"),
            total_reviews=10,
            is_active=True,
        )
        db.add(d)
        made[slug] = d
    await db.flush()
    return made


async def _search(db, specialty):
    return await aria_service.search_doctors_for_aria(
        db, specialty=specialty, city=None, query=None
    )


async def test_urology_never_returns_a_neurologist(db, doctors):
    """The bug, in one assertion."""
    found = await _search(db, "urology")
    assert [d.specialty for d in found] == ["Urology"]


async def test_neurology_is_unaffected(db, doctors):
    found = await _search(db, "neurology")
    assert [d.specialty for d in found] == ["Neurology"]


async def test_greek_prefix_shorthand_still_matches(db, doctors):
    """"cardio"/"neuro" shorthands are what the keyword tables emit — the fix
    must not break them by demanding an exact slug."""
    found = await _search(db, "neuro")
    specialties = {d.specialty for d in found}
    assert specialties == {"Neurology", "Neurosurgery"}


async def test_exact_slug_outranks_a_prefix_match(db, doctors):
    """"neuro" must lead with Neurology, not bury it under Neurosurgery."""
    found = await _search(db, "neurology")
    assert found[0].specialty == "Neurology"


async def test_display_name_with_a_space_matches_a_hyphenated_slug(db, doctors):
    """"General Medicine" matched NOTHING before: the slug is
    "general-medicine" and the old LIKE compared against the spaced form."""
    found = await _search(db, "General Medicine")
    assert [d.specialty for d in found] == ["General Medicine"]


async def test_unknown_specialty_returns_nothing(db, doctors):
    assert await _search(db, "astrology") == []


async def test_no_specialty_returns_everyone(db, doctors):
    found = await _search(db, None)
    assert len(found) == len(doctors)
