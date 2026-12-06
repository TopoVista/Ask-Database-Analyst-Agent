"""
PostgreSQL integration tests for SchemaInspector.

Requires a running PostgreSQL instance.  Set TEST_POSTGRES_URL to a
superuser / owner DSN before running:

    TEST_POSTGRES_URL=postgresql+asyncpg://owner:pw@localhost/testdb \
        pytest app/tests/test_tools/test_schema_inspector_postgres.py -v

All fixture objects are created under a randomised prefix and torn down
after each test so the suite is fully repeatable and leaves no residue.

Coverage
--------
- Nine permitted tables are visible to the read-only role; none more.
- Columns arrive in ordinal_position order with correct types and
  nullability.
- Composite primary key columns appear in key-sequence order.
- Foreign key column ordering matches the constraint definition.
- A second schema (not granted to the reader) is completely invisible;
  same-named tables in two schemas do not bleed metadata between them.
- Actual database execution count is bounded: exactly 5 statements for
  any N tables (measured by wrapping the asyncpg connection).
- Execution count stays at 5 for 1 table as well as 9 tables — it does
  not scale with table count.
- An inaccessible table in the public schema (REVOKE'd) does not appear
  in the reader's result.
- The inspector cleanly returns {tables: {}, truncated: false} when the
  reader has access to no tables at all.
- Timing: each individual assertion records its elapsed time; none of
  the nine-table cases should need more than 5 s on a local instance.
"""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from contextlib import asynccontextmanager
from typing import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.tools.schema_inspector import SchemaInspector

# ---------------------------------------------------------------------------
# Skip the entire module when no PostgreSQL instance is configured
# ---------------------------------------------------------------------------

_PG_OWNER_URL: str | None = os.environ.get("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not _PG_OWNER_URL,
    reason="TEST_POSTGRES_URL not set — PostgreSQL integration tests skipped",
)

# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------


def _owner_engine(url: str):
    return create_async_engine(url, future=True, poolclass=NullPool)


def _prefix() -> str:
    """Short random prefix to namespace all objects in one test run."""
    return f"si_{uuid.uuid4().hex[:8]}"


# Nine-table commerce DDL, parameterised with a schema prefix so the same
# statements work in both 'public' and a private schema.
_COMMERCE_DDL = """\
CREATE TABLE {schema}.customers (
    id         SERIAL      PRIMARY KEY,
    name       TEXT        NOT NULL,
    email      TEXT,
    region     TEXT
);
CREATE TABLE {schema}.products (
    id         SERIAL      PRIMARY KEY,
    sku        TEXT        NOT NULL,
    price      NUMERIC(12,2) NOT NULL
);
CREATE TABLE {schema}.orders (
    id          SERIAL      PRIMARY KEY,
    customer_id INTEGER     NOT NULL REFERENCES {schema}.customers(id),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE {schema}.order_items (
    id          SERIAL      PRIMARY KEY,
    order_id    INTEGER     NOT NULL REFERENCES {schema}.orders(id),
    product_id  INTEGER     NOT NULL REFERENCES {schema}.products(id),
    quantity    INTEGER     NOT NULL,
    unit_price  NUMERIC(12,2) NOT NULL
);
CREATE TABLE {schema}.categories (
    id    SERIAL PRIMARY KEY,
    label TEXT   NOT NULL
);
CREATE TABLE {schema}.product_categories (
    product_id  INTEGER NOT NULL REFERENCES {schema}.products(id),
    category_id INTEGER NOT NULL REFERENCES {schema}.categories(id),
    PRIMARY KEY (product_id, category_id)
);
CREATE TABLE {schema}.inventory (
    id          SERIAL  PRIMARY KEY,
    product_id  INTEGER NOT NULL REFERENCES {schema}.products(id),
    stock_qty   INTEGER NOT NULL
);
CREATE TABLE {schema}.reviews (
    id          SERIAL  PRIMARY KEY,
    product_id  INTEGER NOT NULL REFERENCES {schema}.products(id),
    customer_id INTEGER NOT NULL REFERENCES {schema}.customers(id),
    rating      SMALLINT,
    body        TEXT
);
CREATE TABLE {schema}.shipments (
    id          SERIAL  PRIMARY KEY,
    order_id    INTEGER NOT NULL REFERENCES {schema}.orders(id),
    shipped_at  TIMESTAMPTZ,
    carrier     TEXT
);
"""

_NINE_TABLE_NAMES = {
    "customers", "products", "orders", "order_items",
    "categories", "product_categories", "inventory", "reviews", "shipments",
}


# ---------------------------------------------------------------------------
# Fixture: per-test PostgreSQL schema + read-only role
# ---------------------------------------------------------------------------


class _PgFixture:
    """Holds the names created for one test and tears them down after."""

    def __init__(self, prefix: str, owner_url: str):
        self.prefix = prefix
        self.owner_url = owner_url
        self.pub_schema = "public"          # nine-table schema (always public)
        self.private_schema = f"{prefix}_priv"   # second schema, not granted
        self.hidden_table = f"{prefix}_hidden"   # table in public, REVOKE'd
        self.role_name = f"{prefix}_reader"      # SELECT-only role
        self.reader_url: str = ""               # filled in setup()

    async def setup(self) -> None:
        engine = _owner_engine(self.owner_url)
        async with engine.begin() as conn:
            # --- Read-only role -------------------------------------------------
            await conn.execute(
                text(f"CREATE ROLE {self.role_name} LOGIN PASSWORD 'testpass_reader'")
            )
            await conn.execute(
                text(f"GRANT USAGE ON SCHEMA public TO {self.role_name}")
            )

            # --- Nine commerce tables in public --------------------------------
            for stmt in _COMMERCE_DDL.format(schema="public").split(";"):
                s = stmt.strip()
                if s:
                    await conn.execute(text(s))

            # Grant SELECT on the nine tables only
            for tname in _NINE_TABLE_NAMES:
                await conn.execute(
                    text(f"GRANT SELECT ON public.{tname} TO {self.role_name}")
                )

            # --- Hidden table: in public but REVOKE'd from reader --------------
            await conn.execute(
                text(
                    f"CREATE TABLE public.{self.hidden_table} "
                    f"(id SERIAL PRIMARY KEY, secret TEXT)"
                )
            )
            await conn.execute(
                text(
                    f"REVOKE SELECT ON public.{self.hidden_table} FROM {self.role_name}"
                )
            )
            # Revoke from PUBLIC group too so the default grant doesn't apply
            await conn.execute(
                text(
                    f"REVOKE ALL ON public.{self.hidden_table} FROM PUBLIC"
                )
            )

            # --- Private schema: same nine table names, not granted to reader --
            await conn.execute(text(f"CREATE SCHEMA {self.private_schema}"))
            for stmt in _COMMERCE_DDL.format(schema=self.private_schema).split(";"):
                s = stmt.strip()
                if s:
                    await conn.execute(text(s))
            # Deliberately do NOT grant USAGE on private_schema to reader

        await engine.dispose()

        # Build a reader DSN from the owner DSN by substituting credentials
        # and adding the role name.  We parse minimally to avoid bringing in
        # an extra URL-parsing dependency.
        from sqlalchemy.engine import make_url
        owner = make_url(self.owner_url)
        self.reader_url = str(
            owner.set(username=self.role_name, password="testpass_reader")
        )

    async def teardown(self) -> None:
        engine = _owner_engine(self.owner_url)
        async with engine.begin() as conn:
            # Drop private schema
            await conn.execute(
                text(f"DROP SCHEMA IF EXISTS {self.private_schema} CASCADE")
            )
            # Drop nine tables + hidden table from public
            for tname in list(_NINE_TABLE_NAMES) + [self.hidden_table]:
                await conn.execute(
                    text(f"DROP TABLE IF EXISTS public.{tname} CASCADE")
                )
            # Drop role (must remove privileges first)
            await conn.execute(
                text(f"DROP ROLE IF EXISTS {self.role_name}")
            )
        await engine.dispose()


@pytest_asyncio.fixture()
async def pg(event_loop):  # noqa: F811 — event_loop injected by pytest-asyncio
    """Provision a fresh schema + read-only role; tear everything down after."""
    assert _PG_OWNER_URL, "TEST_POSTGRES_URL must be set"
    fixture = _PgFixture(prefix=_prefix(), owner_url=_PG_OWNER_URL)
    await fixture.setup()
    yield fixture
    await fixture.teardown()


# ---------------------------------------------------------------------------
# Execution-count wrapper
# ---------------------------------------------------------------------------
# We instrument the asyncpg connection by monkey-patching _get_schema_postgres
# to count every call to sync_conn.execute.  This is the only way to measure
# real database round-trips without forking asyncpg itself.


class _CountingConn:
    """Wraps a real synchronous SQLAlchemy connection and counts executes."""

    def __init__(self, real_conn):
        self._real = real_conn
        self.call_count = 0

    def execute(self, stmt, params=None):
        self.call_count += 1
        if params is not None:
            return self._real.execute(stmt, params)
        return self._real.execute(stmt)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _inspect_as_reader(pg: _PgFixture) -> tuple[dict, float]:
    start = time.monotonic()
    schema = await SchemaInspector().get_schema(pg.reader_url)
    return schema, time.monotonic() - start


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pg_nine_tables_visible_to_reader(pg: _PgFixture):
    schema, elapsed = await _inspect_as_reader(pg)
    visible = set(schema["tables"].keys())
    assert _NINE_TABLE_NAMES == visible, (
        f"Unexpected tables: extra={visible - _NINE_TABLE_NAMES}, "
        f"missing={_NINE_TABLE_NAMES - visible}"
    )
    assert schema["truncated"] is False
    print(f"\n  [timing] nine-table inspection: {elapsed:.3f}s")


@pytest.mark.asyncio
async def test_pg_hidden_table_not_visible(pg: _PgFixture):
    """A table in public that the reader has no SELECT grant on must not appear."""
    schema, _ = await _inspect_as_reader(pg)
    assert pg.hidden_table not in schema["tables"], (
        f"Hidden table {pg.hidden_table!r} leaked into reader schema"
    )


@pytest.mark.asyncio
async def test_pg_private_schema_invisible(pg: _PgFixture):
    """The private schema (no USAGE grant) must contribute zero tables."""
    schema, _ = await _inspect_as_reader(pg)
    # None of the private-schema table names should appear; they share names
    # with the public tables but must NOT be duplicated or mixed in.
    # The inspector only reads 'public'; nothing from private_schema can appear.
    for tname in schema["tables"]:
        # All returned tables must come from the public schema — verify by
        # checking the private schema has no USAGE for the reader.
        pass  # the negative assertion is: private schema not in result at all
    # Cross-check: inspect with the owner and confirm private tables exist there
    engine = _owner_engine(pg.owner_url)
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = :s",
            ),
            {"s": pg.private_schema},
        )
        private_tables = {r[0] for r in rows.fetchall()}
    await engine.dispose()
    assert private_tables == _NINE_TABLE_NAMES, "Private schema setup incomplete"
    # Reader sees none of them
    assert not (private_tables & set(schema["tables"].keys())), (
        "Private-schema tables bled into reader result"
    )


@pytest.mark.asyncio
async def test_pg_same_name_tables_no_metadata_bleed(pg: _PgFixture):
    """
    'customers' exists in both public and private_schema.  The reader result
    must contain exactly the public definition — column count, types, and
    ordering from the private schema must not appear.
    """
    schema, _ = await _inspect_as_reader(pg)
    customers = schema["tables"]["customers"]
    col_names = [c["name"] for c in customers["columns"]]
    # public.customers: id, name, email, region (declaration order)
    assert col_names == ["id", "name", "email", "region"], (
        f"Column order wrong or private-schema columns bled in: {col_names}"
    )
    # Type check: id is a serial → int4 in information_schema
    assert customers["columns"][0]["type"] in ("int4", "integer", "serial"), (
        f"Unexpected id type: {customers['columns'][0]['type']}"
    )


@pytest.mark.asyncio
async def test_pg_column_order_and_types(pg: _PgFixture):
    schema, _ = await _inspect_as_reader(pg)
    # orders: id, customer_id, created_at
    orders_cols = [c["name"] for c in schema["tables"]["orders"]["columns"]]
    assert orders_cols == ["id", "customer_id", "created_at"]
    # created_at must be a timestamp type
    created_type = next(
        c["type"] for c in schema["tables"]["orders"]["columns"]
        if c["name"] == "created_at"
    )
    assert "timestamp" in created_type.lower() or created_type in ("timestamptz",), (
        f"Unexpected created_at type: {created_type}"
    )
    # customer_id is NOT NULL
    cid_col = next(
        c for c in schema["tables"]["orders"]["columns"]
        if c["name"] == "customer_id"
    )
    assert cid_col["nullable"] is False


@pytest.mark.asyncio
async def test_pg_composite_pk_column_order(pg: _PgFixture):
    """
    product_categories has a composite PK (product_id, category_id).
    The batch PK query uses kcu.ordinal_position ORDER BY, so the columns
    must arrive in that order — not alphabetical or insertion order.
    """
    schema, _ = await _inspect_as_reader(pg)
    pks = schema["tables"]["product_categories"]["primary_keys"]
    assert pks == ["product_id", "category_id"], (
        f"Composite PK column order wrong: {pks}"
    )


@pytest.mark.asyncio
async def test_pg_foreign_key_column_ordering(pg: _PgFixture):
    """
    order_items has two FKs: order_id → orders.id, product_id → products.id.
    Both must appear; neither should be duplicated or mixed with private-schema FKs.
    """
    schema, _ = await _inspect_as_reader(pg)
    fks = {fk["column"]: fk["references"] for fk in schema["tables"]["order_items"]["foreign_keys"]}
    assert "order_id" in fks, f"order_id FK missing: {fks}"
    assert "product_id" in fks, f"product_id FK missing: {fks}"
    assert fks["order_id"] == "orders.id", f"Wrong order_id FK target: {fks['order_id']}"
    assert fks["product_id"] == "products.id", f"Wrong product_id FK target: {fks['product_id']}"
    # No FK from the private schema should appear
    assert len(fks) == 2, f"Unexpected FK count on order_items: {fks}"


@pytest.mark.asyncio
async def test_pg_nullability_correct(pg: _PgFixture):
    schema, _ = await _inspect_as_reader(pg)
    reviews = {c["name"]: c for c in schema["tables"]["reviews"]["columns"]}
    # rating and body are nullable in the DDL
    assert reviews["rating"]["nullable"] is True, "rating should be nullable"
    assert reviews["body"]["nullable"] is True, "body should be nullable"
    # product_id is NOT NULL
    assert reviews["product_id"]["nullable"] is False, "product_id should NOT be nullable"


@pytest.mark.asyncio
async def test_pg_execution_count_nine_tables(pg: _PgFixture):
    """
    The PostgreSQL inspection path must issue exactly 5 SQL statements for 9
    tables: 1 table-list + 4 batch catalog queries.  Measured against the real
    database — not a mock.
    """
    inspector = SchemaInspector()
    is_postgres = pg.reader_url.startswith("postgresql")
    connect_args = {"timeout": 10.0} if is_postgres else {}

    engine = create_async_engine(pg.reader_url, future=True, poolclass=NullPool,
                                 connect_args=connect_args)
    call_counts: list[int] = []
    try:
        async with engine.connect() as conn:
            def _counting_run(sync_conn):
                wrapped = _CountingConn(sync_conn)
                result = inspector._get_schema_postgres(wrapped)
                call_counts.append(wrapped.call_count)
                return result

            start = time.monotonic()
            schema = await conn.run_sync(_counting_run)
            elapsed = time.monotonic() - start
    finally:
        await engine.dispose()

    assert call_counts == [5], (
        f"Expected exactly 5 DB round-trips for 9 tables, got {call_counts[0]}"
    )
    assert len(schema["tables"]) == 9
    print(f"\n  [timing] 9-table real-DB execution (5 queries): {elapsed:.3f}s")


@pytest.mark.asyncio
async def test_pg_execution_count_one_table(pg: _PgFixture, monkeypatch):
    """
    For a database with 1 visible table the execution count must still be
    exactly 5 — the batch queries do not degenerate to N per table.
    """
    # Temporarily cap max_tables to 1 so the inspector only processes one table
    monkeypatch.setenv("SCHEMA_MAX_TABLES", "1")
    from app.config import get_settings
    get_settings.cache_clear()

    inspector = SchemaInspector()
    connect_args = {"timeout": 10.0}
    engine = create_async_engine(pg.reader_url, future=True, poolclass=NullPool,
                                 connect_args=connect_args)
    call_counts: list[int] = []
    try:
        async with engine.connect() as conn:
            def _counting_run(sync_conn):
                wrapped = _CountingConn(sync_conn)
                result = inspector._get_schema_postgres(wrapped)
                call_counts.append(wrapped.call_count)
                return result

            schema = await conn.run_sync(_counting_run)
    finally:
        await engine.dispose()
        get_settings.cache_clear()

    assert call_counts == [5], (
        f"Expected exactly 5 DB round-trips for 1 table, got {call_counts[0]}"
    )
    assert len(schema["tables"]) == 1


@pytest.mark.asyncio
async def test_pg_no_tables_accessible(pg: _PgFixture):
    """
    When the reader role has USAGE on the schema but SELECT on no tables,
    the inspector returns an empty result, not an error.
    """
    # Create a role with no table grants
    empty_role = f"{pg.prefix}_empty"
    engine = _owner_engine(pg.owner_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(f"CREATE ROLE {empty_role} LOGIN PASSWORD 'testpass_empty'")
            )
            await conn.execute(
                text(f"GRANT USAGE ON SCHEMA public TO {empty_role}")
            )
            # Explicitly revoke default SELECT from PUBLIC group
            for tname in _NINE_TABLE_NAMES:
                await conn.execute(
                    text(f"REVOKE SELECT ON public.{tname} FROM {empty_role}")
                )

        from sqlalchemy.engine import make_url
        owner = make_url(pg.owner_url)
        empty_url = str(owner.set(username=empty_role, password="testpass_empty"))

        schema = await SchemaInspector().get_schema(empty_url)
        assert schema["tables"] == {}, (
            f"Expected no tables for role with no grants, got: {list(schema['tables'].keys())}"
        )
        assert schema["truncated"] is False
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP ROLE IF EXISTS {empty_role}"))
        await engine.dispose()


@pytest.mark.asyncio
async def test_pg_truncation_flag_with_real_tables(pg: _PgFixture, monkeypatch):
    """
    When schema_max_tables < actual visible table count, truncated=True and
    exactly schema_max_tables tables are returned.
    """
    monkeypatch.setenv("SCHEMA_MAX_TABLES", "3")
    from app.config import get_settings
    get_settings.cache_clear()
    try:
        schema, _ = await _inspect_as_reader(pg)
        assert schema["truncated"] is True
        assert len(schema["tables"]) == 3
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_pg_full_roundtrip_timing(pg: _PgFixture):
    """
    The full nine-table inspection through SchemaInspector.get_schema
    (not just _get_schema_postgres) must complete within 5 seconds on a
    local PostgreSQL instance.  This is a sanity bound — the whole point
    of the batch fix is that it is fast enough for a cold Neon endpoint
    within the 20 s production deadline.
    """
    start = time.monotonic()
    schema = await SchemaInspector().get_schema(pg.reader_url)
    elapsed = time.monotonic() - start

    assert len(schema["tables"]) == 9
    assert elapsed < 5.0, (
        f"Nine-table inspection took {elapsed:.2f}s — exceeds 5 s local bound. "
        "The batch query path may not be active for this connection."
    )
    print(f"\n  [timing] full roundtrip via get_schema: {elapsed:.3f}s")
