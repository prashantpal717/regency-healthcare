from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

# Import settings and Base so metadata is populated
from app.config import settings
from app.database import Base
import app.models  # noqa: F401 — registers all ORM models

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Override sqlalchemy.url with settings value
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)

target_metadata = Base.metadata

# SQLite needs render_as_batch=True for ALTER TABLE support
_is_sqlite = settings.DATABASE_URL.startswith("sqlite")


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=_is_sqlite,
    )
    with context.begin_transaction():
        context.run_migrations()


def _ensure_wide_version_table(connection) -> None:  # type: ignore[no-untyped-def]
    # Alembic's default alembic_version.version_num is VARCHAR(32), but several
    # revision ids here exceed it (0067_whatsapp_outbound_dispatches = 33,
    # 0075_insurance_claim_preauth_fields = 35). Postgres enforces the limit,
    # so a fresh `alembic upgrade head` dies with StringDataRightTruncationError
    # and rolls back the whole upgrade; SQLite ignores varchar lengths, which is
    # why the test suite never catches it. Create/widen the table before Alembic
    # does, so both fresh deploys and previously-patched DBs converge on 255.
    if connection.dialect.name != "postgresql":
        return
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS alembic_version ("
        "version_num VARCHAR(255) NOT NULL, "
        "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"
    )
    connection.exec_driver_sql(
        "ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(255)"
    )
    # Commit now: the DDL above autobegins a transaction on this connection,
    # and when one is already open Alembic assumes it's externally managed and
    # never commits — the whole run would silently roll back at close.
    connection.commit()


def do_run_migrations(connection):  # type: ignore[no-untyped-def]
    _ensure_wide_version_table(connection)
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=_is_sqlite,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = create_async_engine(settings.DATABASE_URL)
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
