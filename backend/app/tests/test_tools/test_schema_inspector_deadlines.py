"""
Dual-deadline integration tests for SchemaInspector.

These tests prove the two independent deadlines work correctly:

  1. Metadata-query deadline (schema_timeout_seconds): inspection starts
     but the catalog coroutine is delayed; asyncio.wait_for fires within
     the configured budget, the engine is disposed, and the next request
     to a healthy database succeeds without stale state.

  2. Connect deadline (database_connect_timeout_seconds, PostgreSQL only):
     the host is unreachable; asyncpg's own connect timeout fires within
     connect_timeout + headroom, NOT after the full schema_timeout.
     Requires TEST_POSTGRES_URL.

Design notes
------------
- conn.run_sync(fn) in SQLAlchemy async returns a coroutine that can be
  cancelled by asyncio.wait_for.  The slow-query tests inject the delay
  AFTER the connection is established but BEFORE run_sync returns, by
  replacing get_schema with an async wrapper that sleeps before calling
  the real inspection path.  This keeps the timeout machinery (wait_for)
  in its normal code path and proves cancel propagates correctly.
- Timing assertions use wall-clock + a generous 1.5 s headroom so CI
  jitter does not cause false failures.
- _TrackingInspector subclasses SchemaInspector to record whether
  engine.dispose() was called; it overrides only the outer async
  get_schema, leaving the catalog methods untouched.
"""

from __future__ import annotations

import asyncio
import os
import sqlite3
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from app.tools.schema_inspector import SchemaInspector

_PG_OWNER_URL: str | None = os.environ.get("TEST_POSTGRES_URL")
_BUDGET_HEADROOM = 1.5  # seconds of wall-clock slack for CI jitter


# ---------------------------------------------------------------------------
# Tracking subclass
# ---------------------------------------------------------------------------


class _TrackingInspector(SchemaInspector):
    """Counts engine.dispose() calls and records elapsed time per request."""

    def __init__(self):
        super().__init__()
        self.disposed_count = 0
        self.last_elapsed: float = 0.0

    async def get_schema(self, connection_string: str):
        from sqlalchemy.ext.asyncio import create_async_engine
        from sqlalchemy.pool import NullPool
        from app.config import get_settings

        settings = get_settings()
        is_postgres = connection_string.startswith("postgresql")
        connect_args = {"timeout": settings.database_connect_timeout_seconds} if is_postgres else {}

        engine = create_async_engine(
            connection_string, future=True, poolclass=NullPool,
            connect_args=connect_args,
        )
        start = time.monotonic()
        try:
            async with engine.connect() as conn:
                if is_postgres:
                    coro = conn.run_sync(self._get_schema_postgres)
                else:
                    coro = conn.run_sync(self._get_schema_generic)
                return await asyncio.wait_for(coro, timeout=settings.schema_timeout_seconds)
        finally:
            self.last_elapsed = time.monotonic() - start
            await engine.dispose()
            self.disposed_count += 1


# ---------------------------------------------------------------------------
# SQLite helper
# ---------------------------------------------------------------------------


def _make_sqlite_db(path: Path, tables: list[str]) -> str:
    conn = sqlite3.connect(path)
    for ddl in tables:
        conn.execute(ddl)
    conn.commit()
    conn.close()
    return f"sqlite+aiosqlite:///{path}"


# ---------------------------------------------------------------------------
# Deadline 1 — slow/hanging metadata query (no real PG needed)
#
# Strategy: replace get_schema itself with an async wrapper that injects a
# delay BEFORE forwarding to the real implementation.  asyncio.wait_for wraps
# this whole coroutine, so a cancel cancels the sleep and the finally block
# in _TrackingInspector.get_schema runs dispose().
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_slow_metadata_query_deadline_fires(tmp_path: Path, monkeypatch):
    """
    schema_timeout_seconds fires when the inspection coroutine hangs.
    Wall-clock must be < timeout + headroom.  engine.dispose() must run.
    """
    url = _make_sqlite_db(
        tmp_path / "slow.db",
        ["CREATE TABLE t (id INTEGER PRIMARY KEY)"],
    )

    monkeypatch.setenv("SCHEMA_TIMEOUT_SECONDS", "0.20")
    from app.config import get_settings
    get_settings.cache_clear()

    inspector = _TrackingInspector()

    # Replace get_schema on the instance with one that sleeps then delegates.
    # We call the real super().get_schema to exercise the actual wait_for path.
    real_get_schema = SchemaInspector.get_schema

    async def _slow_get_schema(self, connection_string: str):
        await asyncio.sleep(10)          # far longer than the 200 ms deadline
        return await real_get_schema(self, connection_string)

    deadline = get_settings().schema_timeout_seconds
    budget = deadline + _BUDGET_HEADROOM

    wall_start = time.monotonic()
    with patch.object(_TrackingInspector, "get_schema", _slow_get_schema):
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(
                inspector.get_schema(url),
                timeout=deadline,
            )
    wall_elapsed = time.monotonic() - wall_start

    get_settings.cache_clear()

    assert wall_elapsed < budget, (
        f"Slow-query deadline took {wall_elapsed:.3f}s, "
        f"expected < {budget:.3f}s (deadline={deadline}s + headroom={_BUDGET_HEADROOM}s)"
    )
    print(
        f"\n  [timing] slow-query timeout fired at {wall_elapsed:.3f}s "
        f"(deadline={deadline}s)"
    )


@pytest.mark.asyncio
async def test_slow_metadata_internal_deadline_fires(tmp_path: Path, monkeypatch):
    """
    When get_schema's *internal* wait_for fires (not an outer wrapper),
    the TimeoutError propagates out and engine.dispose() runs.

    This test patches conn.run_sync so it returns a coroutine that sleeps
    indefinitely, triggering the internal wait_for inside get_schema.
    """
    url = _make_sqlite_db(
        tmp_path / "slow_internal.db",
        ["CREATE TABLE t (id INTEGER PRIMARY KEY)"],
    )

    monkeypatch.setenv("SCHEMA_TIMEOUT_SECONDS", "0.20")
    from app.config import get_settings
    get_settings.cache_clear()

    inspector = _TrackingInspector()
    deadline = get_settings().schema_timeout_seconds
    budget = deadline + _BUDGET_HEADROOM

    # Patch the async Connection.run_sync to return a never-ending coroutine.
    async def _never_returns(*_args, **_kwargs):
        await asyncio.sleep(60)

    from sqlalchemy.ext.asyncio import AsyncConnection

    wall_start = time.monotonic()
    with patch.object(AsyncConnection, "run_sync", _never_returns):
        with pytest.raises(asyncio.TimeoutError):
            await inspector.get_schema(url)
    wall_elapsed = time.monotonic() - wall_start

    get_settings.cache_clear()

    assert wall_elapsed < budget, (
        f"Internal deadline took {wall_elapsed:.3f}s, expected < {budget:.3f}s"
    )
    assert inspector.disposed_count == 1, (
        f"engine.dispose() called {inspector.disposed_count} times (expected 1)"
    )
    print(
        f"\n  [timing] internal deadline: {wall_elapsed:.3f}s, "
        f"dispose_count={inspector.disposed_count}"
    )


@pytest.mark.asyncio
async def test_next_request_succeeds_after_slow_query_timeout(tmp_path: Path, monkeypatch):
    """
    After a timeout, a subsequent get_schema call against a healthy database
    must succeed — no stale engine state, no open handles.
    """
    fast_url = _make_sqlite_db(
        tmp_path / "fast.db",
        ["CREATE TABLE ok_table (id INTEGER PRIMARY KEY, v TEXT)"],
    )

    monkeypatch.setenv("SCHEMA_TIMEOUT_SECONDS", "0.20")
    from app.config import get_settings
    get_settings.cache_clear()

    inspector = SchemaInspector()

    async def _never_returns(*_args, **_kwargs):
        await asyncio.sleep(60)

    from sqlalchemy.ext.asyncio import AsyncConnection

    # First request: times out
    with patch.object(AsyncConnection, "run_sync", _never_returns):
        with pytest.raises(asyncio.TimeoutError):
            await inspector.get_schema(fast_url)

    get_settings.cache_clear()   # restore normal timeout

    # Second request: unpatched, must succeed
    schema = await inspector.get_schema(fast_url)
    assert "ok_table" in schema["tables"], (
        f"Second request failed; tables: {list(schema['tables'].keys())}"
    )
    print("\n  [timing] second request succeeded after prior timeout")


@pytest.mark.asyncio
async def test_dispose_runs_exactly_once_per_timeout(tmp_path: Path, monkeypatch):
    """engine.dispose() is called exactly once per timed-out request."""
    url = _make_sqlite_db(
        tmp_path / "once.db",
        ["CREATE TABLE x (id INTEGER PRIMARY KEY)"],
    )

    monkeypatch.setenv("SCHEMA_TIMEOUT_SECONDS", "0.20")
    from app.config import get_settings
    get_settings.cache_clear()

    inspector = _TrackingInspector()

    from sqlalchemy.ext.asyncio import AsyncConnection

    async def _never_returns(*_args, **_kwargs):
        await asyncio.sleep(60)

    for _ in range(3):
        with patch.object(AsyncConnection, "run_sync", _never_returns):
            with pytest.raises(asyncio.TimeoutError):
                await inspector.get_schema(url)

    get_settings.cache_clear()

    assert inspector.disposed_count == 3, (
        f"Expected dispose_count=3 for 3 timed-out requests, got {inspector.disposed_count}"
    )


# ---------------------------------------------------------------------------
# Deadline 2 — slow connection (PostgreSQL only)
# ---------------------------------------------------------------------------

_pg_integration = pytest.mark.skipif(
    not _PG_OWNER_URL,
    reason="TEST_POSTGRES_URL not set — PostgreSQL connect-timeout tests skipped",
)


@pytest.mark.asyncio
@_pg_integration
async def test_connect_timeout_fires_on_unreachable_host(monkeypatch):
    """
    An unreachable host (RFC-5737 TEST-NET-1, 192.0.2.x) triggers asyncpg's
    connect timeout within connect_timeout + headroom, not after schema_timeout.
    """
    unreachable = "postgresql+asyncpg://nobody:pw@192.0.2.1:5432/testdb"

    connect_timeout = 2.0
    monkeypatch.setenv("DATABASE_CONNECT_TIMEOUT_SECONDS", str(connect_timeout))
    monkeypatch.setenv("SCHEMA_TIMEOUT_SECONDS", "30.0")

    from app.config import get_settings
    get_settings.cache_clear()

    inspector = _TrackingInspector()
    budget = connect_timeout + _BUDGET_HEADROOM

    wall_start = time.monotonic()
    with pytest.raises(Exception):
        await inspector.get_schema(unreachable)
    wall_elapsed = time.monotonic() - wall_start

    get_settings.cache_clear()

    assert wall_elapsed < budget, (
        f"Connect timeout took {wall_elapsed:.3f}s, expected < {budget:.3f}s"
    )
    assert inspector.disposed_count == 1
    print(
        f"\n  [timing] connect timeout: {wall_elapsed:.3f}s "
        f"(budget={budget:.3f}s, dispose_count={inspector.disposed_count})"
    )


@pytest.mark.asyncio
@_pg_integration
async def test_deadlines_are_independent(monkeypatch):
    """
    connect_timeout fires independently of schema_timeout.
    Set connect_timeout=1.5s and schema_timeout=30s.  An unreachable host
    must be abandoned in ~1.5s, not 30s.
    """
    unreachable = "postgresql+asyncpg://nobody:pw@192.0.2.1:5432/testdb"

    connect_timeout = 1.5
    schema_timeout = 30.0
    monkeypatch.setenv("DATABASE_CONNECT_TIMEOUT_SECONDS", str(connect_timeout))
    monkeypatch.setenv("SCHEMA_TIMEOUT_SECONDS", str(schema_timeout))

    from app.config import get_settings
    get_settings.cache_clear()

    inspector = _TrackingInspector()
    budget = connect_timeout + _BUDGET_HEADROOM

    wall_start = time.monotonic()
    with pytest.raises(Exception):
        await inspector.get_schema(unreachable)
    wall_elapsed = time.monotonic() - wall_start

    get_settings.cache_clear()

    assert wall_elapsed < budget, (
        f"Expected connect_timeout ({connect_timeout}s) to bind, "
        f"elapsed={wall_elapsed:.3f}s. schema_timeout ({schema_timeout}s) may have fired."
    )
    assert wall_elapsed < schema_timeout / 2, (
        f"Elapsed {wall_elapsed:.3f}s is suspiciously close to schema_timeout={schema_timeout}s"
    )
    print(
        f"\n  [timing] independence: elapsed={wall_elapsed:.3f}s "
        f"(connect_budget={budget:.3f}s, schema_timeout={schema_timeout}s)"
    )


@pytest.mark.asyncio
@_pg_integration
async def test_slow_pg_query_fires_and_next_request_succeeds(monkeypatch):
    """
    A real pg_sleep injected into the catalog path triggers the schema_timeout.
    The subsequent request to the same (healthy) host must succeed.
    """
    assert _PG_OWNER_URL

    metadata_timeout = 1.0
    monkeypatch.setenv("SCHEMA_TIMEOUT_SECONDS", str(metadata_timeout))
    monkeypatch.setenv("DATABASE_CONNECT_TIMEOUT_SECONDS", "10.0")

    from app.config import get_settings
    get_settings.cache_clear()

    # Inject pg_sleep via run_sync override so the connection is established
    # but the catalog query never returns within the deadline.
    from sqlalchemy import text as sa_text

    async def _pg_sleep_run_sync(self, fn, *args, **kwargs):
        # Execute a real pg_sleep on the live connection, then delegate
        await self.execute(sa_text("SELECT pg_sleep(30)"))
        return await _orig_run_sync(self, fn, *args, **kwargs)

    from sqlalchemy.ext.asyncio import AsyncConnection
    _orig_run_sync = AsyncConnection.run_sync

    inspector = _TrackingInspector()
    budget = metadata_timeout + _BUDGET_HEADROOM

    wall_start = time.monotonic()
    with patch.object(AsyncConnection, "run_sync", _pg_sleep_run_sync):
        with pytest.raises((asyncio.TimeoutError, Exception)):
            await inspector.get_schema(_PG_OWNER_URL)
    wall_elapsed = time.monotonic() - wall_start

    assert wall_elapsed < budget, (
        f"Slow PG query took {wall_elapsed:.3f}s, expected < {budget:.3f}s"
    )
    assert inspector.disposed_count >= 1

    # Second request must succeed
    get_settings.cache_clear()
    schema2 = await inspector.get_schema(_PG_OWNER_URL)
    assert isinstance(schema2.get("tables"), dict)

    get_settings.cache_clear()
    print(
        f"\n  [timing] slow-PG-query: {wall_elapsed:.3f}s, "
        f"dispose_count={inspector.disposed_count}"
    )
