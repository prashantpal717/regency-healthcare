"""Async SQLAlchemy engine, session factory, and ORM base classes.

This module is the single integration point between SQLAlchemy and the rest
of the codebase. Every model inherits from :class:`Base`, every router uses
:func:`get_db` to obtain a session, and the engine is configured here based
on the database URL scheme.

Architecture
------------
- One :class:`AsyncEngine` per process, created lazily at import time.
- :data:`AsyncSessionLocal` is the session factory used by FastAPI's
  dependency-injection layer (see :func:`get_db`).
- Sessions are short-lived: one per request, opened by the dependency,
  closed in the ``finally`` block. ``expire_on_commit=False`` keeps loaded
  objects usable after commit (important for streaming responses).

SQLite vs PostgreSQL
--------------------
In dev we default to SQLite via ``aiosqlite`` so the server starts on a
fresh checkout. SQLite ignores ``pool_size`` / ``max_overflow`` and needs
``check_same_thread=False``. In production set a Postgres URL and the
connection pool is configured with sensible defaults (10 + 20 overflow).

ORM conventions
---------------
- Use portable types only: ``sa.Uuid(native_uuid=True)``, ``sa.JSON``,
  ``sa.String``. Do **not** import from ``sqlalchemy.dialects.postgresql``
  — it breaks SQLite tests and Alembic batch migrations.
- Generate UUID PKs Python-side (``default=uuid.uuid4``) rather than via
  ``server_default=text("gen_random_uuid()")`` (Postgres-only).
- Inherit from :class:`TimestampMixin` to get ``created_at`` /
  ``updated_at`` columns with database-side defaults.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any  # noqa: F401  (kept for downstream type hints)

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.config import settings


# ── Engine ───────────────────────────────────────────────────────────────────
# SQLite (aiosqlite) does not accept connection-pool kwargs and needs
# `check_same_thread=False` so async tasks can share the connection. Branch
# on the URL scheme so the same code works in dev (SQLite) and prod (Postgres).
_is_sqlite = settings.DATABASE_URL.startswith("sqlite")

# Test harness flag: when set, use NullPool so no asyncpg connection is ever
# reused across event loops. pytest-asyncio runs each test in its own loop,
# and a pooled connection created in one loop fails ("attached to a different
# loop") when reused in another — NullPool opens a fresh connection per
# checkout, eliminating the class of failure. No effect in dev/prod.
_disable_pool = os.getenv("DB_DISABLE_POOL") == "1"

if _is_sqlite:
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=False,
        connect_args={"check_same_thread": False},
    )
elif _disable_pool:
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(settings.DATABASE_URL, echo=False, poolclass=NullPool)
else:
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=False,
        pool_pre_ping=True,   # cheap liveness check before reusing a conn
        pool_size=10,
        max_overflow=20,
    )

#: Session factory used by FastAPI dependencies.
#:
#: ``expire_on_commit=False`` keeps loaded ORM objects readable after commit,
#: which matters when a route returns a model instance (FastAPI serialises
#: it after the session has been closed).
AsyncSessionLocal = async_sessionmaker(
    engine,
    expire_on_commit=False,
    class_=AsyncSession,
)


class Base(DeclarativeBase):
    """Declarative base every ORM model inherits from.

    Defined here (rather than in each model file) so Alembic auto-generation
    can discover all models via a single import of ``app.models``.

    The explicit ``naming_convention`` gives every constraint a deterministic
    name. This is required for Alembic **batch** migrations on SQLite (local
    dev): batch mode recreates the table and must re-emit reflected
    constraints, which fails with "Constraint must have a name" for any
    constraint an older migration created unnamed. ``op.batch_alter_table``
    inherits this convention from the target metadata, so all batch
    migrations can auto-name those constraints. Postgres (prod) never uses
    batch mode, so production DDL is unaffected.
    """

    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class TimestampMixin:
    """Adds ``created_at`` and ``updated_at`` columns to a model.

    Both are managed by the database (`server_default=func.now()`,
    `onupdate=func.now()` for ``updated_at``) so they're correct even for
    raw SQL writes outside the ORM.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency that yields a request-scoped database session.

    The session is opened on entry, yielded to the route, and closed in the
    ``finally`` block whether the route succeeds or raises. Routes mutate
    state via explicit ``await session.commit()`` — there is no auto-commit.

    Yields:
        :class:`AsyncSession`: A session bound to the shared engine.

    Example:
        >>> @router.get("/things")
        ... async def list_things(db: AsyncSession = Depends(get_db)):
        ...     result = await db.execute(select(Thing))
        ...     return result.scalars().all()
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def check_db() -> bool:
    """Return ``True`` if a trivial ``SELECT 1`` round-trips successfully.

    Used by ``/health`` and ``/ready`` endpoints. Swallows every exception
    so a transient outage doesn't propagate to the caller; the boolean is
    enough for readiness probes.
    """
    from sqlalchemy import text

    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
