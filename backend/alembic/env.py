from __future__ import annotations

import asyncio
from logging.config import fileConfig
from pathlib import Path
import sys
from uuid import uuid4

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

# Alembic runs this module with its own directory on sys.path. Add the
# backend root explicitly so `alembic -c alembic/alembic.ini upgrade head`
# works both locally and in the /app Docker workdir on Render.
BACKEND_ROOT = str(Path(__file__).resolve().parent.parent)
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from app.config import get_settings
from app.models.database import Base
from app.models.connection import DBConnection
from app.models.dataset import Dataset
from app.models.investigation import (
    Document,
    DocumentEvidence,
    DocumentPage,
    Investigation,
    InvestigationTask,
)
from app.models.query_embedding import QueryEmbedding
from app.models.query_history import QueryHistory
from app.models.schema_cache import SchemaCache
from app.models.session import QuerySession
from app.models.user import User

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()

# ✅ Force Alembic to use your async DB URL from .env
DATABASE_URL = settings.database_url

target_metadata = Base.metadata


def migration_database_url(database_url: str) -> str:
    """Avoid asyncpg prepared-statement invalidation while applying DDL."""
    if not database_url.startswith("postgresql+asyncpg:"):
        return database_url

    separator = "&" if "?" in database_url else "?"
    return f"{database_url}{separator}prepared_statement_cache_size=0"


def run_migrations_offline() -> None:
    context.configure(
        url=DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine_kwargs = {
        "poolclass": pool.NullPool,
        "future": True,
    }
    if DATABASE_URL.startswith("postgresql+asyncpg:"):
        engine_kwargs["connect_args"] = {
            "prepared_statement_name_func": lambda: f"__alembic_{uuid4()}__",
        }

    connectable = create_async_engine(migration_database_url(DATABASE_URL), **engine_kwargs)

    async with connectable.connect() as connection:
        if DATABASE_URL.startswith("postgresql+asyncpg:"):
            # This runs through asyncpg's simple-query path before Alembic
            # prepares its version-table query. It clears stale statements
            # left by a managed PostgreSQL proxy after schema DDL.
            raw_connection = await connection.get_raw_connection()
            await raw_connection.driver_connection.execute("DISCARD ALL")
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
