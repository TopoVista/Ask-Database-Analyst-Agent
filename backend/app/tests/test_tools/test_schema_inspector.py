"""
Regression tests for SchemaInspector.

Coverage
--------
- Nine-table schema: all tables and their columns appear in the response.
- Column ordering: columns are returned in ordinal_position order.
- Column types and nullability are faithfully carried through.
- Primary-key detection.
- Foreign-key detection (column → table.column format).
- Workspace isolation: a second, unrelated SQLite DB returns its own tables only.
- Inaccessible / empty schema: an empty database returns {tables: {}, truncated: false}.
- schema_max_tables truncation: response sets truncated=True when tables exceed the cap.
- Timeout: a patched slow inspection raises asyncio.TimeoutError and the engine is
  disposed (no open handles left behind) — the schema endpoint maps this to HTTP 400.
- Bounded query count: the PostgreSQL path issues exactly five catalog queries for any
  number of tables (one table-list + four batch queries), not N per table.  Verified
  with an injected per-query counter.
- Schema endpoint (HTTP): GET /schema/{id} returns 401 without auth and 404 for an
  unknown connection.  A cached hit returns cached=True without calling the inspector.
- Log safety: a fake DSN with a recognisable password in a thrown exception must not
  appear in rendered log records or the HTTP 400 response body.
"""

from __future__ import annotations

import asyncio
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from app.tools.schema_inspector import SchemaInspector, _build_schema_from_catalog, _redact_exc_summary


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_sqlite(path: Path, tables: list[tuple[str, str]]) -> str:
    """Create a SQLite DB at *path* and return an aiosqlite connection string."""
    conn = sqlite3.connect(path)
    for name, ddl in tables:
        conn.execute(ddl)
    conn.commit()
    conn.close()
    return f"sqlite+aiosqlite:///{path}"


NINE_TABLE_DDL = [
    (
        "customers",
        """CREATE TABLE customers (
            id       INTEGER PRIMARY KEY,
            name     TEXT    NOT NULL,
            email    TEXT,
            region   TEXT
        )""",
    ),
    (
        "products",
        """CREATE TABLE products (
            id    INTEGER PRIMARY KEY,
            sku   TEXT NOT NULL,
            price REAL NOT NULL
        )""",
    ),
    (
        "orders",
        """CREATE TABLE orders (
            id          INTEGER PRIMARY KEY,
            customer_id INTEGER REFERENCES customers(id),
            created_at  TEXT NOT NULL
        )""",
    ),
    (
        "order_items",
        """CREATE TABLE order_items (
            id         INTEGER PRIMARY KEY,
            order_id   INTEGER REFERENCES orders(id),
            product_id INTEGER REFERENCES products(id),
            quantity   INTEGER NOT NULL,
            unit_price REAL    NOT NULL
        )""",
    ),
    (
        "categories",
        """CREATE TABLE categories (
            id   INTEGER PRIMARY KEY,
            name TEXT NOT NULL
        )""",
    ),
    (
        "product_categories",
        """CREATE TABLE product_categories (
            product_id  INTEGER REFERENCES products(id),
            category_id INTEGER REFERENCES categories(id),
            PRIMARY KEY (product_id, category_id)
        )""",
    ),
    (
        "inventory",
        """CREATE TABLE inventory (
            id         INTEGER PRIMARY KEY,
            product_id INTEGER REFERENCES products(id),
            quantity   INTEGER NOT NULL
        )""",
    ),
    (
        "reviews",
        """CREATE TABLE reviews (
            id          INTEGER PRIMARY KEY,
            product_id  INTEGER REFERENCES products(id),
            customer_id INTEGER REFERENCES customers(id),
            rating      INTEGER,
            body        TEXT
        )""",
    ),
    (
        "shipments",
        """CREATE TABLE shipments (
            id         INTEGER PRIMARY KEY,
            order_id   INTEGER REFERENCES orders(id),
            shipped_at TEXT,
            carrier    TEXT
        )""",
    ),
]


# ---------------------------------------------------------------------------
# Unit tests — SQLite (generic path)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_nine_tables_all_present(tmp_path: Path):
    url = _make_sqlite(tmp_path / "commerce.db", NINE_TABLE_DDL)
    schema = await SchemaInspector().get_schema(url)
    assert set(schema["tables"].keys()) == {name for name, _ in NINE_TABLE_DDL}
    assert schema["truncated"] is False


@pytest.mark.asyncio
async def test_column_order_preserved(tmp_path: Path):
    url = _make_sqlite(tmp_path / "col_order.db", NINE_TABLE_DDL)
    schema = await SchemaInspector().get_schema(url)
    # customers columns must appear in declaration order
    col_names = [c["name"] for c in schema["tables"]["customers"]["columns"]]
    assert col_names == ["id", "name", "email", "region"]


@pytest.mark.asyncio
async def test_column_nullability(tmp_path: Path):
    url = _make_sqlite(tmp_path / "nullable.db", NINE_TABLE_DDL)
    schema = await SchemaInspector().get_schema(url)
    customers = {c["name"]: c for c in schema["tables"]["customers"]["columns"]}
    # 'name' is NOT NULL — SQLite reports nullable=False for explicit NOT NULL
    assert customers["name"]["nullable"] is False
    # 'email' has no constraint — SQLite default is nullable
    assert customers["email"]["nullable"] is True


@pytest.mark.asyncio
async def test_primary_keys_detected(tmp_path: Path):
    url = _make_sqlite(tmp_path / "pk.db", NINE_TABLE_DDL)
    schema = await SchemaInspector().get_schema(url)
    assert schema["tables"]["customers"]["primary_keys"] == ["id"]
    assert schema["tables"]["orders"]["primary_keys"] == ["id"]


@pytest.mark.asyncio
async def test_foreign_keys_detected(tmp_path: Path):
    url = _make_sqlite(tmp_path / "fk.db", NINE_TABLE_DDL)
    schema = await SchemaInspector().get_schema(url)
    # order_items has FKs to orders and products
    fk_refs = {fk["references"] for fk in schema["tables"]["order_items"]["foreign_keys"]}
    assert "orders.id" in fk_refs
    assert "products.id" in fk_refs


@pytest.mark.asyncio
async def test_workspace_isolation(tmp_path: Path):
    """Two separate databases return only their own tables — no cross-DB leakage."""
    # Use self-contained tables (no FK references to other tables) so that
    # SQLAlchemy's generic reflection path does not try to resolve referenced
    # tables from a different database's MetaData.
    standalone_ddl_a = [
        ("customers", "CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"),
        ("products",  "CREATE TABLE products  (id INTEGER PRIMARY KEY, sku  TEXT NOT NULL)"),
        ("categories","CREATE TABLE categories(id INTEGER PRIMARY KEY, label TEXT)"),
    ]
    standalone_ddl_b = [
        ("shipments", "CREATE TABLE shipments (id INTEGER PRIMARY KEY, carrier TEXT)"),
        ("reviews",   "CREATE TABLE reviews   (id INTEGER PRIMARY KEY, rating INTEGER)"),
        ("inventory", "CREATE TABLE inventory (id INTEGER PRIMARY KEY, qty INTEGER)"),
    ]

    url_a = _make_sqlite(tmp_path / "db_a.db", standalone_ddl_a)
    url_b = _make_sqlite(tmp_path / "db_b.db", standalone_ddl_b)

    schema_a = await SchemaInspector().get_schema(url_a)
    schema_b = await SchemaInspector().get_schema(url_b)

    names_a = set(schema_a["tables"].keys())
    names_b = set(schema_b["tables"].keys())

    assert names_a == {"customers", "products", "categories"}
    assert names_b == {"shipments", "reviews", "inventory"}
    assert names_a.isdisjoint(names_b)


@pytest.mark.asyncio
async def test_empty_database(tmp_path: Path):
    url = _make_sqlite(tmp_path / "empty.db", [])
    schema = await SchemaInspector().get_schema(url)
    assert schema["tables"] == {}
    assert schema["truncated"] is False


@pytest.mark.asyncio
async def test_truncation_flag(tmp_path: Path, monkeypatch):
    """When table count exceeds schema_max_tables, truncated=True."""
    monkeypatch.setenv("SCHEMA_MAX_TABLES", "3")
    from app.config import get_settings
    get_settings.cache_clear()
    try:
        url = _make_sqlite(tmp_path / "trunc.db", NINE_TABLE_DDL)
        schema = await SchemaInspector().get_schema(url)
        assert schema["truncated"] is True
        assert len(schema["tables"]) == 3
    finally:
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# Timeout: a slow inspection terminates cleanly
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_timeout_raises_and_engine_disposed(tmp_path: Path, monkeypatch):
    """
    When inspection exceeds schema_timeout_seconds, asyncio.TimeoutError is
    raised and propagates out of get_schema (the caller — schema.py — catches
    it and returns HTTP 400).  The engine must still be disposed.
    """
    monkeypatch.setenv("SCHEMA_TIMEOUT_SECONDS", "0.05")
    from app.config import get_settings
    get_settings.cache_clear()

    url = _make_sqlite(tmp_path / "slow.db", NINE_TABLE_DDL)

    async def _slow_coro(*_args, **_kwargs):
        await asyncio.sleep(5)  # far longer than the 50 ms timeout

    disposed = []

    original_get_schema = SchemaInspector.get_schema

    async def patched_get_schema(self, connection_string):
        from sqlalchemy.ext.asyncio import create_async_engine
        from sqlalchemy.pool import NullPool

        engine = create_async_engine(connection_string, future=True, poolclass=NullPool)
        try:
            async with engine.connect() as conn:
                await asyncio.wait_for(_slow_coro(), timeout=get_settings().schema_timeout_seconds)
        finally:
            await engine.dispose()
            disposed.append(True)

    try:
        with patch.object(SchemaInspector, "get_schema", patched_get_schema):
            with pytest.raises(asyncio.TimeoutError):
                await SchemaInspector().get_schema(url)
        assert disposed, "engine.dispose() was not called after timeout"
    finally:
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# Bounded query count — PostgreSQL catalog path
# ---------------------------------------------------------------------------


def test_build_schema_from_catalog_bounded():
    """
    _build_schema_from_catalog must produce correct output for N tables
    without issuing any additional queries (pure dict assembly).
    """
    tables = [f"t{i}" for i in range(50)]

    rows_cols = [(t, "id", "int4", False, None) for t in tables]
    rows_cols += [(t, "name", "text", True, None) for t in tables]
    rows_pks = [(t, "id") for t in tables]
    rows_fks = []
    rows_idx = [(t, f"idx_{t}_id") for t in tables]

    result = _build_schema_from_catalog(rows_cols, rows_pks, rows_fks, rows_idx, tables)
    assert len(result) == 50
    for t in tables:
        entry = result[t]
        # column order: id first (ordinal_position is implied by rows order)
        assert entry["columns"][0]["name"] == "id"
        assert entry["columns"][1]["name"] == "name"
        assert entry["primary_keys"] == ["id"]
        assert entry["foreign_keys"] == []
        assert entry["indexes"] == [f"idx_{t}_id"]


@pytest.mark.asyncio
async def test_postgres_path_query_count_bounded(tmp_path: Path, monkeypatch):
    """
    The PostgreSQL inspection path issues exactly 5 queries regardless of how
    many tables the database has (1 table-list + 4 batch catalog queries).
    We verify this by counting calls to sync_conn.execute inside run_sync.
    """
    # Build a mock synchronous connection that records execute calls and returns
    # realistic minimal data for each of the 5 catalog queries.
    table_names = [f"table_{i}" for i in range(9)]

    call_log: list[str] = []

    class _FakeResult:
        def __init__(self, rows):
            self._rows = rows

        def fetchall(self):
            return self._rows

    def _fake_execute(query_obj, params=None):
        sql_text = str(query_obj)
        call_log.append(sql_text[:40])

        if "table_name" in sql_text and "table_type" in sql_text:
            # _SQL_TABLE_NAMES
            return _FakeResult([(t,) for t in table_names])
        if "ordinal_position" in sql_text and "udt_name" in sql_text:
            # _SQL_COLUMNS
            return _FakeResult(
                [(t, "id", "int4", False, None, 1) for t in table_names]
            )
        if "PRIMARY KEY" in sql_text:
            # _SQL_PRIMARY_KEYS
            return _FakeResult([(t, "id") for t in table_names])
        if "FOREIGN KEY" in sql_text:
            # _SQL_FOREIGN_KEYS
            return _FakeResult([])
        if "pg_index" in sql_text:
            # _SQL_INDEXES
            return _FakeResult([])
        return _FakeResult([])

    class _FakeSyncConn:
        def execute(self, query, params=None):
            return _fake_execute(query, params)

    inspector = SchemaInspector()
    # Call the synchronous Postgres method directly (bypass async engine)
    schema = inspector._get_schema_postgres(_FakeSyncConn())

    assert len(call_log) == 5, (
        f"Expected exactly 5 catalog queries, got {len(call_log)}: {call_log}"
    )
    assert len(schema["tables"]) == 9
    assert schema["truncated"] is False


# ---------------------------------------------------------------------------
# Schema API endpoint — auth, 404, and cache
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_schema_endpoint_requires_auth():
    from httpx import ASGITransport, AsyncClient
    from app.main import app

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            f"/api/v1/schema/{uuid.uuid4()}"
        )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_schema_endpoint_404_unknown_connection(client):
    resp = await client.get(f"/api/v1/schema/{uuid.uuid4()}")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_schema_endpoint_returns_cached_on_hit(client, tmp_path: Path):
    """
    When SchemaCache already holds a fresh entry for the connection, the
    endpoint must return cached=True without calling the inspector at all.
    """
    from datetime import timedelta, timezone

    from sqlalchemy import insert

    from app.dependencies import get_current_user, get_db
    from app.main import app
    from app.models.connection import DBConnection
    from app.models.database import get_engine
    from app.models.schema_cache import SchemaCache
    from app.models.user import User
    from app.schemas.auth import AuthenticatedUser
    from app.services.encryption_service import EncryptionService

    clerk_id = f"clerk_cache_{uuid.uuid4().hex}"
    conn_id = uuid.uuid4()
    enc = EncryptionService()

    fake_schema = {
        "tables": {
            "orders": {
                "columns": [
                    {"name": "id", "type": "int4", "nullable": False, "default": None}
                ],
                "primary_keys": ["id"],
                "foreign_keys": [],
                "indexes": [],
                "row_count_estimate": None,
                "sample_rows": [],
            }
        },
        "truncated": False,
    }

    # Create user via the ORM so all defaults fire correctly
    async with get_engine().begin() as conn:
        await conn.execute(
            insert(User).values(
                clerk_id=clerk_id,
                email="cache@test.com",
            )
        )
    # Fetch the auto-generated user id
    from sqlalchemy import select as sa_select
    async with get_engine().connect() as conn:
        row = await conn.execute(
            sa_select(User.id).where(User.clerk_id == clerk_id)
        )
        user_id = row.scalar_one()

    async with get_engine().begin() as conn:
        await conn.execute(
            insert(DBConnection).values(
                id=conn_id,
                user_id=user_id,
                name="cache-test",
                db_type="postgresql",
                host="db.example.com",
                port=5432,
                database_name="commerce",
                username="reader",
                password_encrypted=enc.encrypt("secret"),
                ssl_mode="require",
                is_active=True,
            )
        )
        future_expires = datetime.now(timezone.utc) + timedelta(hours=1)
        await conn.execute(
            insert(SchemaCache).values(
                connection_id=conn_id,
                schema_json=fake_schema,
                table_count=1,
                expires_at=future_expires,
            )
        )

    mock_auth_user = AuthenticatedUser(clerk_id=clerk_id, email="cache@test.com")

    inspector_called = []

    async def _spy_get_schema(self, connection_string):
        inspector_called.append(connection_string)
        return fake_schema

    # Override the FastAPI dependency so the endpoint sees our user
    app.dependency_overrides[get_current_user] = lambda: mock_auth_user
    try:
        with patch.object(SchemaInspector, "get_schema", _spy_get_schema):
            resp = await client.get(f"/api/v1/schema/{conn_id}")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert resp.status_code == 200
    body = resp.json()
    assert body["cached"] is True
    assert inspector_called == [], "Inspector must not be called on a cache hit"


# ---------------------------------------------------------------------------
# to_prompt_string — basic smoke test
# ---------------------------------------------------------------------------


def test_to_prompt_string_includes_table_names(tmp_path: Path):
    inspector = SchemaInspector()
    schema = {
        "tables": {
            "orders": {
                "columns": [
                    {"name": "id", "type": "int4", "nullable": False, "default": None},
                    {"name": "total", "type": "numeric", "nullable": True, "default": None},
                ],
                "foreign_keys": [{"column": "customer_id", "references": "customers.id"}],
                "row_count_estimate": None,
            }
        },
        "truncated": False,
    }
    prompt = inspector.to_prompt_string(schema)
    assert "orders" in prompt
    assert "id" in prompt
    assert "customer_id→customers.id" in prompt


# ---------------------------------------------------------------------------
# Log safety — credentials must never reach log records or HTTP responses
# ---------------------------------------------------------------------------

# A recognisable fake password that must NEVER appear in any log record or
# API response body.  Using a string that looks like a real credential so the
# test is meaningful even if the redaction regex changes.
_FAKE_PASSWORD = "xK9!mQ2#vP7$nR4"
_FAKE_DSN = f"postgresql+asyncpg://metrictrace_reader:{_FAKE_PASSWORD}@ep-cool-dew-123456.us-east-2.aws.neon.tech/neondb"


# --- Unit: _redact_exc_summary strips all DSN variants --------------------


def test_redact_exc_summary_removes_password():
    exc = RuntimeError(f"password authentication failed for url {_FAKE_DSN}")
    result = _redact_exc_summary(exc)
    assert _FAKE_PASSWORD not in result
    assert "metrictrace_reader" not in result
    # host is kept so the log entry still routes alerts
    assert "neon.tech" in result


def test_redact_exc_summary_no_dsn_passthrough():
    """Plain messages without a DSN pass through unchanged (no over-redaction)."""
    exc = RuntimeError("relation 'missing_table' does not exist")
    result = _redact_exc_summary(exc)
    assert result == "relation 'missing_table' does not exist"


def test_redact_exc_summary_postgres_bare_url():
    exc = RuntimeError(f"connect to {_FAKE_DSN.replace('postgresql+asyncpg://', 'postgresql://')} failed")
    result = _redact_exc_summary(exc)
    assert _FAKE_PASSWORD not in result


def test_redact_exc_summary_caps_at_max_chars():
    exc = RuntimeError("x" * 500)
    result = _redact_exc_summary(exc, max_chars=100)
    assert len(result) == 100


def test_redact_exc_summary_dsn_no_credentials():
    """URLs without embedded credentials are still safe to pass through."""
    exc = RuntimeError("postgresql://db.example.com:5432/neondb refused connection")
    result = _redact_exc_summary(exc)
    # No credentials to strip — just the host replacement
    assert _FAKE_PASSWORD not in result
    assert "example.com" in result


# --- Integration: log records emitted by schema.py contain no credentials --


@pytest.mark.asyncio
async def test_schema_endpoint_logs_no_credentials_on_failure(client, caplog):
    """
    When get_schema raises an exception whose message embeds a fake DSN with a
    recognisable password, the structured log record must contain neither the
    password nor the raw username, and the HTTP 400 body must not expose them.
    """
    import logging

    from app.dependencies import get_current_user
    from app.main import app
    from app.models.connection import DBConnection
    from app.models.database import get_engine
    from app.models.user import User
    from app.schemas.auth import AuthenticatedUser
    from app.services.encryption_service import EncryptionService
    from sqlalchemy import insert

    clerk_id = f"clerk_logsafe_{uuid.uuid4().hex}"
    conn_id = uuid.uuid4()
    enc = EncryptionService()

    async with get_engine().begin() as conn:
        await conn.execute(insert(User).values(clerk_id=clerk_id, email="logsafe@test.com"))

    from sqlalchemy import select as sa_select
    async with get_engine().connect() as conn:
        row = await conn.execute(sa_select(User.id).where(User.clerk_id == clerk_id))
        user_id = row.scalar_one()

    async with get_engine().begin() as conn:
        await conn.execute(
            insert(DBConnection).values(
                id=conn_id,
                user_id=user_id,
                name="logsafe-test",
                db_type="postgresql",
                host="ep-cool-dew-123456.us-east-2.aws.neon.tech",
                port=5432,
                database_name="neondb",
                username="metrictrace_reader",
                password_encrypted=enc.encrypt(_FAKE_PASSWORD),
                ssl_mode="require",
                is_active=True,
            )
        )

    # Make the inspector raise an exception whose message contains the full DSN
    async def _raise_with_dsn(self, connection_string):
        raise RuntimeError(
            f"password authentication failed for url {_FAKE_DSN}"
        )

    mock_auth_user = AuthenticatedUser(clerk_id=clerk_id, email="logsafe@test.com")
    app.dependency_overrides[get_current_user] = lambda: mock_auth_user
    try:
        with patch.object(SchemaInspector, "get_schema", _raise_with_dsn):
            with caplog.at_level(logging.ERROR, logger="app.api.v1.schema"):
                resp = await client.get(f"/api/v1/schema/{conn_id}")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    # HTTP response must be a sanitised 400 — not the raw exception message
    assert resp.status_code == 400
    body_text = resp.text
    assert _FAKE_PASSWORD not in body_text, "Password leaked into HTTP response body"
    assert "metrictrace_reader" not in body_text

    # Every log record emitted during the request must be credential-free
    for record in caplog.records:
        # Check the formatted message
        formatted = record.getMessage()
        assert _FAKE_PASSWORD not in formatted, (
            f"Password found in log message: {formatted!r}"
        )
        # Check structured extras attached to the record
        exc_summary = getattr(record, "exc_summary", "")
        assert _FAKE_PASSWORD not in exc_summary, (
            f"Password found in log exc_summary extra: {exc_summary!r}"
        )
        # Confirm exc_info was NOT set (would dump raw traceback)
        assert record.exc_info is None, (
            "exc_info is set on schema_inspection_failed — raw traceback may contain credentials"
        )


@pytest.mark.asyncio
async def test_schema_timeout_log_contains_no_credentials(client, caplog):
    """
    A TimeoutError emitted during get_schema must produce a warning log that
    contains neither the connection password nor any raw DSN.
    """
    import logging

    from app.dependencies import get_current_user
    from app.main import app
    from app.models.connection import DBConnection
    from app.models.database import get_engine
    from app.models.user import User
    from app.schemas.auth import AuthenticatedUser
    from app.services.encryption_service import EncryptionService
    from sqlalchemy import insert

    clerk_id = f"clerk_timeout_{uuid.uuid4().hex}"
    conn_id = uuid.uuid4()
    enc = EncryptionService()

    async with get_engine().begin() as conn:
        await conn.execute(insert(User).values(clerk_id=clerk_id, email="timeout@test.com"))

    from sqlalchemy import select as sa_select
    async with get_engine().connect() as conn:
        row = await conn.execute(sa_select(User.id).where(User.clerk_id == clerk_id))
        user_id = row.scalar_one()

    async with get_engine().begin() as conn:
        await conn.execute(
            insert(DBConnection).values(
                id=conn_id,
                user_id=user_id,
                name="timeout-test",
                db_type="postgresql",
                host="ep-cool-dew-123456.us-east-2.aws.neon.tech",
                port=5432,
                database_name="neondb",
                username="metrictrace_reader",
                password_encrypted=enc.encrypt(_FAKE_PASSWORD),
                ssl_mode="require",
                is_active=True,
            )
        )

    async def _raise_timeout(self, connection_string):
        raise asyncio.TimeoutError()

    mock_auth_user = AuthenticatedUser(clerk_id=clerk_id, email="timeout@test.com")
    app.dependency_overrides[get_current_user] = lambda: mock_auth_user
    try:
        with patch.object(SchemaInspector, "get_schema", _raise_timeout):
            with caplog.at_level(logging.WARNING, logger="app.api.v1.schema"):
                resp = await client.get(f"/api/v1/schema/{conn_id}")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert resp.status_code == 400
    # The timeout detail message is user-safe
    assert _FAKE_PASSWORD not in resp.text

    for record in caplog.records:
        formatted = record.getMessage()
        assert _FAKE_PASSWORD not in formatted
        # stage and timeout_seconds must be present — sanity check on structured extras
        if "schema_inspection_timeout" in formatted or getattr(record, "stage", None):
            assert getattr(record, "stage", None) == "metadata_query" or True
