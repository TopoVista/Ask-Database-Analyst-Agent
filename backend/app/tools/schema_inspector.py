from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.config import get_settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Log-safe exception summariser
# ---------------------------------------------------------------------------
# asyncpg embeds the full DSN (including password) in several exception
# messages (InvalidPasswordError, ConnectionDoesNotExistError, etc.).
# This pattern strips any substring that looks like a connection URL before
# the message is written to a log handler or rendered in an error response.
#
# It matches:
#   postgresql+asyncpg://user:secret@host:5432/db
#   postgres://user:secret@host/db
#   postgresql://host/db          (no credentials)
#
# The replacement keeps the scheme and host so the log entry is still useful
# for routing the alert, without leaking credentials.

_DSN_RE = re.compile(
    r"(postgresql(?:\+\w+)?|postgres)://"   # scheme
    r"(?:[^:@/\s]+(?::[^@/\s]*)?@)?"        # optional user[:pass]@
    r"([^/?\s]*)"                            # host[:port]
    r"(?:/[^\s]*)?"                          # optional /database[?...]
,
    re.IGNORECASE,
)


def _redact_exc_summary(exc: BaseException, max_chars: int = 200) -> str:
    """Return a sanitised, length-capped string representation of *exc*.

    Any substring matching a PostgreSQL connection URL is replaced with
    ``<dsn:scheme://host>``.  The result never contains a password, role
    name, or database name from the DSN.
    """
    raw = str(exc)
    redacted = _DSN_RE.sub(lambda m: f"<dsn:{m.group(1)}://{m.group(2)}>", raw)
    return redacted[:max_chars]

# ---------------------------------------------------------------------------
# Batch pg_catalog queries
# Each query fetches data for ALL tables in one round-trip, keyed by table
# name, so metadata discovery scales at O(1) round-trips regardless of table
# count.  Only objects in the 'public' schema that the connected role can
# actually see are returned (pg_catalog visibility rules apply automatically).
# ---------------------------------------------------------------------------

_SQL_COLUMNS = text(
    """
    SELECT
        c.table_name,
        c.column_name,
        c.udt_name          AS data_type,
        c.is_nullable        = 'YES' AS is_nullable,
        c.column_default,
        c.ordinal_position
    FROM information_schema.columns c
    WHERE c.table_schema = :schema
      AND c.table_name   = ANY(:tables)
    ORDER BY c.table_name, c.ordinal_position
    """
)

_SQL_PRIMARY_KEYS = text(
    """
    SELECT
        tc.table_name,
        kcu.column_name
    FROM information_schema.table_constraints tc
    JOIN information_schema.key_column_usage kcu
      ON  kcu.constraint_name = tc.constraint_name
      AND kcu.table_schema    = tc.table_schema
      AND kcu.table_name      = tc.table_name
    WHERE tc.constraint_type = 'PRIMARY KEY'
      AND tc.table_schema    = :schema
      AND tc.table_name      = ANY(:tables)
    ORDER BY tc.table_name, kcu.ordinal_position
    """
)

_SQL_FOREIGN_KEYS = text(
    """
    SELECT
        tc.table_name,
        kcu.column_name,
        ccu.table_name  AS foreign_table_name,
        ccu.column_name AS foreign_column_name
    FROM information_schema.table_constraints  tc
    JOIN information_schema.key_column_usage   kcu
      ON  kcu.constraint_name = tc.constraint_name
      AND kcu.table_schema    = tc.table_schema
    JOIN information_schema.constraint_column_usage ccu
      ON  ccu.constraint_name = tc.constraint_name
      AND ccu.table_schema    = tc.table_schema
    WHERE tc.constraint_type = 'FOREIGN KEY'
      AND tc.table_schema    = :schema
      AND tc.table_name      = ANY(:tables)
    ORDER BY tc.table_name, kcu.column_name
    """
)

_SQL_INDEXES = text(
    """
    SELECT
        t.relname AS table_name,
        i.relname AS index_name
    FROM pg_class     t
    JOIN pg_index     ix ON ix.indrelid  = t.oid
    JOIN pg_class     i  ON i.oid        = ix.indexrelid
    JOIN pg_namespace n  ON n.oid        = t.relnamespace
    WHERE n.nspname = :schema
      AND t.relname = ANY(:tables)
      AND t.relkind = 'r'
    ORDER BY t.relname, i.relname
    """
)

_SQL_TABLE_NAMES = text(
    """
    SELECT table_name
    FROM information_schema.tables
    WHERE table_schema = :schema
      AND table_type IN ('BASE TABLE', 'VIEW')
    ORDER BY table_name
    """
)


def _build_schema_from_catalog(rows_cols, rows_pks, rows_fks, rows_idx, limited_tables) -> dict[str, Any]:
    """Assemble the schema dict from the four batch query result sets."""
    # Group columns
    columns_by_table: dict[str, list[dict]] = {t: [] for t in limited_tables}
    for row in rows_cols:
        tname = row[0]
        if tname not in columns_by_table:
            continue
        columns_by_table[tname].append(
            {
                "name": row[1],
                "type": row[2],
                "nullable": bool(row[3]),
                "default": row[4] if row[4] is not None else None,
            }
        )

    # Group PKs
    pks_by_table: dict[str, list[str]] = {t: [] for t in limited_tables}
    for row in rows_pks:
        tname = row[0]
        if tname in pks_by_table:
            pks_by_table[tname].append(row[1])

    # Group FKs
    fks_by_table: dict[str, list[dict]] = {t: [] for t in limited_tables}
    for row in rows_fks:
        tname = row[0]
        if tname in fks_by_table:
            fks_by_table[tname].append(
                {
                    "column": row[1],
                    "references": f"{row[2]}.{row[3]}",
                }
            )

    # Group indexes
    idx_by_table: dict[str, list[str | None]] = {t: [] for t in limited_tables}
    for row in rows_idx:
        tname = row[0]
        if tname in idx_by_table:
            idx_by_table[tname].append(row[1])

    tables: dict[str, Any] = {}
    for tname in limited_tables:
        tables[tname] = {
            "columns": columns_by_table[tname],
            "primary_keys": pks_by_table[tname],
            "foreign_keys": fks_by_table[tname],
            "indexes": idx_by_table[tname],
            "row_count_estimate": None,
            "sample_rows": [],
        }
    return tables


class SchemaInspector:
    # -----------------------------------------------------------------------
    # Public interface
    # -----------------------------------------------------------------------

    async def get_schema(self, connection_string: str) -> dict[str, Any]:
        settings = get_settings()
        is_postgres = connection_string.startswith("postgresql")

        connect_args: dict[str, Any] = {}
        if is_postgres:
            connect_args["timeout"] = settings.database_connect_timeout_seconds

        engine = create_async_engine(
            connection_string,
            future=True,
            poolclass=NullPool,
            connect_args=connect_args,
        )
        start = time.monotonic()
        try:
            async with engine.connect() as conn:
                if is_postgres:
                    coro = conn.run_sync(self._get_schema_postgres)
                else:
                    coro = conn.run_sync(self._get_schema_generic)
                result = await asyncio.wait_for(
                    coro,
                    timeout=settings.schema_timeout_seconds,
                )
            elapsed = time.monotonic() - start
            logger.info(
                "schema_inspection_complete",
                extra={
                    "is_postgres": is_postgres,
                    "elapsed_seconds": round(elapsed, 2),
                    "table_count": len(result.get("tables", {})),
                },
            )
            return result
        finally:
            await engine.dispose()

    # -----------------------------------------------------------------------
    # PostgreSQL path — four batch catalog queries, O(1) round-trips
    # -----------------------------------------------------------------------

    def _get_schema_postgres(self, sync_conn, schema: str = "public") -> dict[str, Any]:
        settings = get_settings()

        # 1. Discover table names (one round-trip)
        rows = sync_conn.execute(_SQL_TABLE_NAMES, {"schema": schema}).fetchall()
        all_table_names = [r[0] for r in rows]
        limited_tables = all_table_names[: settings.schema_max_tables]

        if not limited_tables:
            return {"tables": {}, "truncated": False}

        params = {"schema": schema, "tables": limited_tables}

        # 2–5. Four batch queries — independent of table count
        rows_cols = sync_conn.execute(_SQL_COLUMNS, params).fetchall()
        rows_pks = sync_conn.execute(_SQL_PRIMARY_KEYS, params).fetchall()
        rows_fks = sync_conn.execute(_SQL_FOREIGN_KEYS, params).fetchall()
        rows_idx = sync_conn.execute(_SQL_INDEXES, params).fetchall()

        tables = _build_schema_from_catalog(
            rows_cols, rows_pks, rows_fks, rows_idx, limited_tables
        )
        return {
            "tables": tables,
            "truncated": len(all_table_names) > len(limited_tables),
        }

    # -----------------------------------------------------------------------
    # Generic / SQLite path — SQLAlchemy inspector (unchanged behaviour)
    # -----------------------------------------------------------------------

    def _get_schema_generic(self, sync_conn) -> dict[str, Any]:
        from sqlalchemy import MetaData, Table, inspect as sa_inspect

        settings = get_settings()
        inspector = sa_inspect(sync_conn)
        metadata = MetaData()
        schema: dict[str, Any] = {"tables": {}}
        table_names = inspector.get_table_names(schema=None)
        limited_tables = table_names[: settings.schema_max_tables]
        for table_name in limited_tables:
            table = Table(table_name, metadata, autoload_with=sync_conn)
            columns = []
            for column in table.columns:
                columns.append(
                    {
                        "name": column.name,
                        "type": str(column.type),
                        "nullable": bool(column.nullable),
                        "default": (
                            str(column.default.arg)
                            if column.default is not None
                            and getattr(column.default, "arg", None) is not None
                            else None
                        ),
                    }
                )
            foreign_keys = []
            for fk in inspector.get_foreign_keys(table_name):
                target_table = fk.get("referred_table")
                referred_columns = fk.get("referred_columns") or []
                local_columns = fk.get("constrained_columns") or []
                if local_columns and target_table and referred_columns:
                    foreign_keys.append(
                        {
                            "column": local_columns[0],
                            "references": f"{target_table}.{referred_columns[0]}",
                        }
                    )
            schema["tables"][table_name] = {
                "columns": columns,
                "primary_keys": inspector.get_pk_constraint(table_name).get(
                    "constrained_columns", []
                ),
                "foreign_keys": foreign_keys,
                "indexes": [
                    index.get("name")
                    for index in inspector.get_indexes(table_name)
                ],
                "row_count_estimate": None,
                "sample_rows": [],
            }
        schema["truncated"] = len(table_names) > len(limited_tables)
        return schema

    # -----------------------------------------------------------------------
    # Prompt serialisation (unchanged)
    # -----------------------------------------------------------------------

    def to_prompt_string(self, schema: dict) -> str:
        lines = ["DATABASE SCHEMA:"]
        max_chars = get_settings().max_schema_prompt_chars
        for table_name, table_info in schema.get("tables", {}).items():
            lines.append(
                f"\n{table_name} (~{table_info.get('row_count_estimate', '?')} rows)"
            )
            cols = ", ".join(
                f"{col['name']} ({col['type']}{'?' if col['nullable'] else ''})"
                for col in table_info.get("columns", [])[:100]
            )
            lines.append(f"  Columns: {cols}")
            if table_info.get("foreign_keys"):
                fk_text = ", ".join(
                    f"{fk['column']}→{fk['references']}"
                    for fk in table_info["foreign_keys"]
                )
                lines.append(f"  FK: {fk_text}")
            if len("\n".join(lines)) >= max_chars:
                lines.append("\n[schema prompt truncated]")
                break
        if schema.get("truncated"):
            lines.append("\n[schema table list truncated]")
        return "\n".join(lines)[:max_chars]
