"""
Shared fixtures for all backend tests.

Must be the first code to run so env vars are set before app is imported.
The DATABASE_URL override makes AsyncSessionLocal (used by middleware) also
point to the test DB — no patching needed.
"""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from typing import AsyncGenerator

# ── Set env vars BEFORE any app import ────────────────────────────────────────
os.environ["DATABASE_URL"] = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/regency_test",
)
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/1")
os.environ.setdefault("JWT_SECRET", "test-secret-key-must-be-at-least-32-chars!")
os.environ.setdefault("MEILISEARCH_URL", "http://localhost:7700")
os.environ.setdefault("MEILISEARCH_KEY", "regency_meili_dev")
os.environ.setdefault("EMERGENCY_PHONE", "8127248127")
os.environ.setdefault("APP_ENV", "development")
# Force NullPool on the app engine so its connections (used by middleware /
# AsyncSessionLocal) are never reused across pytest-asyncio's per-test event
# loops — the fix for "attached to a different loop".
os.environ["DB_DISABLE_POOL"] = "1"

# ── Now safe to import app ─────────────────────────────────────────────────────
import pytest
import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.database import Base, get_db
from app.main import app
from app.redis_client import get_redis


# ── Fake Redis ─────────────────────────────────────────────────────────────────

class FakeRedis:
    """Minimal in-process async Redis stand-in for tests."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[str, datetime | None]] = {}

    async def get(self, key: str) -> str | None:
        entry = self._store.get(key)
        if not entry:
            return None
        val, exp = entry
        if exp and datetime.now(timezone.utc) > exp:
            self._store.pop(key, None)
            return None
        return val

    async def setex(self, key: str, seconds: int, value: str) -> None:
        self._store[key] = (value, datetime.now(timezone.utc) + timedelta(seconds=seconds))

    async def delete(self, *keys: str) -> None:
        for k in keys:
            self._store.pop(k, None)

    async def incr(self, key: str) -> int:
        current = await self.get(key)
        value = (int(current) if current is not None else 0) + 1
        # Preserve any existing TTL (mirrors app.redis_client._MemoryRedis.incr).
        exp = self._store.get(key, (None, None))[1]
        self._store[key] = (str(value), exp)
        return value

    async def expire(self, key: str, ttl: int) -> None:
        entry = self._store.get(key)
        if entry is not None:
            self._store[key] = (entry[0], datetime.now(timezone.utc) + timedelta(seconds=ttl))

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        pass


# ── Engine & Schema ────────────────────────────────────────────────────────────

_TEST_DB_URL = os.environ["DATABASE_URL"]


async def _build_schema() -> None:
    engine = create_async_engine(_TEST_DB_URL, echo=False, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def _schema():
    # Build the schema ONCE in a throwaway loop. A *synchronous* session
    # fixture (no pytest-asyncio loop scope) so the per-test, function-scoped
    # async fixtures below don't hit a ScopeMismatch against a session loop.
    asyncio.run(_build_schema())
    yield


@pytest.fixture
async def test_engine() -> AsyncGenerator:
    # Function-scoped engine created in the test's own event loop, NullPool so
    # connections are never reused across pytest-asyncio's per-test loops
    # (the fix for "attached to a different loop").
    engine = create_async_engine(_TEST_DB_URL, echo=False, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def db(test_engine) -> AsyncGenerator[AsyncSession, None]:
    # Per-test isolation by wiping all rows BEFORE each test. Services commit
    # real transactions (like production) and the app opens its own
    # connections via ``AsyncSessionLocal`` (middleware), so we must NOT hold a
    # long outer transaction here (that deadlocks against those connections). A
    # fast TRUNCATE gives a clean slate with no held locks.
    async with test_engine.begin() as conn:
        if test_engine.dialect.name == "postgresql":
            names = ", ".join(f'"{t.name}"' for t in reversed(Base.metadata.sorted_tables))
            if names:
                await conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        else:  # sqlite / others — no TRUNCATE
            for table in reversed(Base.metadata.sorted_tables):
                await conn.execute(table.delete())

    factory = async_sessionmaker(test_engine, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.rollback()


@pytest.fixture
def fake_redis() -> FakeRedis:
    return FakeRedis()


# ── HTTP Client with dependency overrides ──────────────────────────────────────

@pytest.fixture
async def client(db: AsyncSession, fake_redis: FakeRedis) -> AsyncGenerator[httpx.AsyncClient, None]:
    async def _db():
        yield db

    async def _redis():
        yield fake_redis

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_redis] = _redis

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


# ── Data factory helpers ────────────────────────────────────────────────────────

@pytest.fixture
async def hospital(db: AsyncSession):
    from app.models.hospital import Hospital
    from decimal import Decimal

    h = Hospital(
        name_en="Test Hospital",
        name_hi="परीक्षण अस्पताल",
        slug="test-hospital",
        city="Kanpur",
        phone="0512-0000000",
        emergency_phone="8127248127",
        total_beds=100,
        icu_beds=10,
        nabh_accredited=True,
        established_year=2000,
    )
    db.add(h)
    await db.flush()
    return h


@pytest.fixture
async def specialty(db: AsyncSession):
    from app.models.specialty import Specialty

    s = Specialty(
        name_en="Cardiology",
        name_hi="हृदय रोग",
        slug="cardiology-test",
        sort_order=1,
    )
    db.add(s)
    await db.flush()
    return s


@pytest.fixture
async def doctor(db: AsyncSession, specialty, hospital):
    from app.models.doctor import Doctor
    from decimal import Decimal

    d = Doctor(
        specialty_id=specialty.id,
        hospital_id=hospital.id,
        full_name="Dr. Test Doctor",
        qualification="MD, DM (Cardiology)",
        experience_years=10,
        photo_initials="TD",
        consultation_fee_inr=500,
        available_days=["Mon", "Tue", "Wed", "Thu", "Fri"],
        languages=["Hindi", "English"],
        rating=Decimal("4.5"),
        total_reviews=100,
        is_active=True,
    )
    db.add(d)
    await db.flush()
    return d


@pytest.fixture
async def slot(db: AsyncSession, doctor):
    import datetime as dt
    from app.models.slot import Slot

    tomorrow = dt.date.today() + dt.timedelta(days=1)
    s = Slot(
        doctor_id=doctor.id,
        date=tomorrow,
        start_time=dt.time(10, 0),
        end_time=dt.time(10, 30),
        is_booked=False,
    )
    db.add(s)
    await db.flush()
    return s


@pytest.fixture
async def patient_with_consent(db: AsyncSession):
    from app.models.patient import Gender, Patient
    from app.models.consent import Consent
    from app.models.user import User, UserRole
    import datetime as dt

    user = User(mobile="9999900001", role=UserRole.patient, is_active=True)
    db.add(user)
    await db.flush()

    patient = Patient(
        user_id=user.id,
        full_name="Test Patient",
        date_of_birth=dt.date(1985, 6, 15),
        gender=Gender.male,
        blood_group="O+",
        conditions=["Hypertension"],
        allergies=["Penicillin"],
        ai_health_score=72,
        ai_score_delta=2,
    )
    db.add(patient)
    await db.flush()

    consent = Consent(
        patient_id=patient.id,
        purpose="medical_care",
        version="1.0",
        granted_at=datetime.now(timezone.utc),
        ip_address="127.0.0.1",
    )
    db.add(consent)
    await db.flush()

    return patient, user


@pytest.fixture
async def auth_token(fake_redis: FakeRedis, patient_with_consent, db: AsyncSession) -> str:
    """Return a valid JWT access token for the test patient."""
    from app.services.auth_service import verify_otp, send_otp

    patient, user = patient_with_consent
    mobile = user.mobile

    await send_otp(mobile, fake_redis)
    tokens = await verify_otp(mobile, "1234", fake_redis, db)
    return tokens.access_token
