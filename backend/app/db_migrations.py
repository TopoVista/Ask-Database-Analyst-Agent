"""Startup migration guard.

Runs ``alembic upgrade head`` programmatically when the database schema is
behind the current migration head.  This keeps SQLite development databases
(which have no external migration runner) automatically up-to-date, and
acts as a safety net on Render if the build hook is misconfigured.

Rules:
- Never resets or drops data.
- Logs clearly when migrations are applied vs already current.
- Raises ``RuntimeError`` on upgrade failure so the app refuses to serve
  requests against an incompatible schema.
- Production environments should still run migrations as a separate pre-start
  step; this guard is a belt-and-braces safeguard, not a replacement.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import structlog

logger = structlog.get_logger(__name__)

# Resolve paths relative to this file so the guard works from any cwd
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
_ALEMBIC_INI  = _BACKEND_ROOT / "alembic" / "alembic.ini"


def _run_migrations_sync() -> bool:
    """Run alembic upgrade head synchronously.  Returns True if any
    migrations were applied, False if already at head."""
    from alembic import command
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from sqlalchemy import create_engine, text

    from app.config import get_settings

    settings = get_settings()

    # Alembic needs a synchronous URL; convert asyncpg / aiosqlite drivers.
    sync_url = (
        settings.database_url
        .replace("postgresql+asyncpg://", "postgresql://")
        .replace("sqlite+aiosqlite://", "sqlite://")
    )

    cfg = Config(str(_ALEMBIC_INI))
    # Override the URL in the ini with the one from settings so we always
    # migrate the right database regardless of what's in alembic.ini.
    cfg.set_main_option("sqlalchemy.url", sync_url)

    engine = create_engine(sync_url, connect_args={"check_same_thread": False} if "sqlite" in sync_url else {})

    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn)
        current_heads = set(ctx.get_current_heads())

    engine.dispose()

    # Read the expected head from the script directory
    from alembic.script import ScriptDirectory
    script = ScriptDirectory.from_config(cfg)
    expected_heads = set(script.get_heads())

    if current_heads == expected_heads:
        logger.info("db_migrations_current", heads=list(current_heads))
        return False

    logger.info(
        "db_migrations_running",
        current=list(current_heads) or ["(none)"],
        target=list(expected_heads),
    )
    command.upgrade(cfg, "head")
    logger.info("db_migrations_complete", heads=list(expected_heads))
    return True


async def ensure_schema_current() -> None:
    """Async wrapper — runs the synchronous Alembic upgrade in a thread
    so it doesn't block the event loop during startup."""
    if not _ALEMBIC_INI.exists():
        logger.warning(
            "db_migrations_skipped",
            reason=f"alembic.ini not found at {_ALEMBIC_INI}",
        )
        return

    try:
        applied = await asyncio.to_thread(_run_migrations_sync)
        if applied:
            logger.info("db_migrations_applied_at_startup")
    except Exception as exc:
        # Let the error surface clearly rather than silently serve requests
        # against an incompatible schema.
        logger.error("db_migrations_failed", error=str(exc))
        raise RuntimeError(
            f"Database migration failed at startup — refusing to start: {exc}"
        ) from exc
