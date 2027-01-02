"""Read-only observed settlement review of two selected PostgreSQL base tables."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, Float, Integer, Numeric, String, Uuid, case, cast, column, func, inspect, select, table, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.specialists.settlement_review import MAX_ROWS, _instant, settlement_review

FIELDS = (("payment_id", "amount", "currency", "captured_at"), ("payout_id", "payment_id", "amount", "currency", "settled_at"))
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}\Z", re.ASCII)


def validate_selection(schema: str, payments: str, payouts: str, window_start: str,
                       window_end: str, observed_through: str) -> tuple[datetime, datetime, datetime]:
    if not all(_IDENTIFIER.fullmatch(x) for x in (schema, payments, payouts)) or payments == payouts:
        raise ValueError("Select two distinct PostgreSQL base tables using explicit schema/table identifiers.")
    start, end, through = map(_instant, (window_start, window_end, observed_through))
    if not start < end <= through or through > datetime.now(timezone.utc):
        raise ValueError("Select a valid past payment window and observed-through UTC cutoff.")
    return start, end, through


def build_feed_query(schema: str, name: str, types: dict[str, Any], fields: tuple[str, ...],
                     start: datetime, end: datetime, limit: int):
    if not all(field in types for field in fields):
        raise ValueError("Selected base table does not have the required canonical feed columns.")
    time_name = fields[-1]
    if not isinstance(types[time_name], DateTime) or not types[time_name].timezone:
        raise ValueError("Feed timestamps must be timestamp with time zone.")
    if not isinstance(types["amount"], (Numeric, Integer)) or isinstance(types["amount"], Float):
        raise ValueError("Feed amounts must use an exact decimal or integer column.")
    for field in fields[:-1]:
        if field == "amount":
            continue
        if not isinstance(types[field], (String, Uuid)):
            raise ValueError("Feed IDs and currency must use text or UUID columns.")
    relation = table(name, *[column(field, types[field]) for field in fields], schema=schema)
    stamp = relation.c[time_name]
    projected = []
    for field in fields[:-1]:
        value = cast(relation.c[field], String)
        length = 32 if field == "amount" else 128 if field.endswith("_id") else 3
        # Prevent unbounded source strings from crossing the process boundary.
        projected.append(case((func.length(value) <= length, value), else_=None).label(field))
    projected.append(stamp)
    return select(*projected).where(stamp >= start, stamp < end).order_by(*projected).limit(limit + 1)


def normalize_rows(rows: list[dict[str, Any]], fields: tuple[str, ...]):
    result = []
    for row in rows:
        stamp = row[fields[-1]]
        if not isinstance(stamp, datetime) or stamp.tzinfo is None:
            raise ValueError("Selected feed includes a timestamp that is not explicitly UTC-convertible.")
        result.append({**row, fields[-1]: stamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")})
    return result


def observed_result(payments, payouts, *, connection_id, schema, payment_table, payout_table,
                    window_start, window_end, observed_through, assert_complete_observation):
    result = settlement_review(payments, payouts, window_start=window_start, window_end=window_end,
        observed_through=observed_through, confirm_selected_feeds=True,
        assert_complete_observation=assert_complete_observation)
    evidence = {"kind": "selected_postgresql_tables", "connection_id": connection_id, "schema": schema,
                "payment_table": payment_table, "payout_table": payout_table,
                "calendar_timezone": "UTC", "snapshot": "repeatable_read_read_only"}
    for label, rows in (("payments", payments), ("payouts", payouts)):
        data = json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        evidence[label] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    result["source_evidence"] = evidence
    result["limitations"][-1] = ("Only bounded rows in the selected tables and UTC windows were read in one read-only snapshot. "
        "No database writes, LLM, or persistence. Null timestamps are outside the selected window; no completeness claim is made. "
        "Feed status, tenant semantics within the database, currency scale and ingestion coverage are caller assertions.")
    return result


async def review_database(connection_string: str, *, connection_id: str, schema: str, payment_table: str,
                          payout_table: str, window_start: str, window_end: str, observed_through: str,
                          assert_complete_observation: bool):
    start, end, through = validate_selection(schema, payment_table, payout_table, window_start, window_end, observed_through)
    if not connection_string.startswith("postgresql+asyncpg://"):
        raise ValueError("Choose an owned PostgreSQL connection.")
    engine = create_async_engine(connection_string, poolclass=NullPool, connect_args={"timeout": 5},
                                 isolation_level="REPEATABLE READ")
    async def run():
        async with engine.connect() as conn:
            await conn.execute(text("SET TRANSACTION READ ONLY"))
            await conn.execute(text("SET LOCAL statement_timeout = '8000ms'"))
            await conn.execute(text("SET LOCAL lock_timeout = '2000ms'"))
            result = []
            remaining = MAX_ROWS
            for name, fields, upper in zip((payment_table, payout_table), FIELDS, (end, through)):
                base = (await conn.execute(text("SELECT 1 FROM information_schema.tables WHERE table_schema=:schema AND table_name=:name AND table_type='BASE TABLE' LIMIT 1"),
                                           {"schema": schema, "name": name})).scalar_one_or_none()
                if base is None:
                    raise ValueError("Selected base table not found.")
                types = await conn.run_sync(lambda sync: {f["name"]: f["type"] for f in inspect(sync).get_columns(name, schema=schema)})
                statement = build_feed_query(schema, name, types, fields, start, upper, remaining)
                rows = [dict(row) for row in (await conn.execute(statement)).mappings().all()]
                if len(rows) > remaining:
                    raise ValueError("Combined payment and payout inputs are limited to 500 rows; no partial result.")
                result.append(normalize_rows(rows, fields))
                remaining -= len(rows)
            return observed_result(*result, connection_id=connection_id, schema=schema, payment_table=payment_table,
                payout_table=payout_table, window_start=window_start, window_end=window_end,
                observed_through=observed_through, assert_complete_observation=assert_complete_observation)
    try:
        return await asyncio.wait_for(run(), timeout=12)
    finally:
        await engine.dispose()
