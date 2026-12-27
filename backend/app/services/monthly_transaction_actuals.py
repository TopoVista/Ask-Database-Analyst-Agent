"""Bounded one-table monthly transaction aggregation, no generated SQL."""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, DateTime, Float, Integer, Numeric, case, cast, column, func, select, table, text, inspect
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

MAX_TRANSACTION_ROWS = 10_000
TRANSACTION_CALENDAR = "UTC"
_MEASURE_LIMIT = 1_000_000_000_000


class TransactionReviewInputError(ValueError):
    """Public input refusal, never raw database exceptions."""


def build_transaction_query(*, schema: str, table_name: str, date_column: str, date_type: Any,
                            measure_column: str, measure_type: Any, aggregation: str,
                            start: str, end: str, row_limit: int = MAX_TRANSACTION_ROWS):
    start_date = date.fromisoformat(start + "-01")
    ey, em = map(int, end.split("-"))
    if ey == 9999 and em == 12:
        raise TransactionReviewInputError("Transaction review must end before 9999-12.")
    end_exclusive = date(ey + (em == 12), 1 if em == 12 else em + 1, 1)
    is_timestamp = isinstance(date_type, DateTime)
    aware = is_timestamp and bool(date_type.timezone)
    if not is_timestamp and not isinstance(date_type, Date):
        raise TransactionReviewInputError("Transaction actuals require an inspected DATE or timestamp field.")
    if aggregation not in {"sum", "count"}:
        raise TransactionReviewInputError("Choose SUM or row COUNT.")
    if aggregation == "sum" and (not isinstance(measure_type, (Integer, Numeric)) or isinstance(measure_type, Float)):
        raise TransactionReviewInputError("SUM requires an exact integer or decimal measure; floating-point fields are not supported.")
    lower = datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc if aware else None) if is_timestamp else start_date
    upper = datetime.combine(end_exclusive, datetime.min.time(), tzinfo=timezone.utc if aware else None) if is_timestamp else end_exclusive
    fields = [column(date_column, date_type)]
    if aggregation == "sum":
        fields.append(column(measure_column, measure_type))
    source = table(table_name, *fields, schema=schema)
    timestamp = source.c[date_column]
    selected = [timestamp.label("observed_at")]
    if aggregation == "sum":
        selected.append(source.c[measure_column].label("observed_value"))
    admitted = select(*selected).where(timestamp >= lower, timestamp < upper).limit(row_limit + 1).subquery("bounded_transactions")
    calendar_value = func.timezone(TRANSACTION_CALENDAR, admitted.c.observed_at) if aware else admitted.c.observed_at
    month = cast(func.date_trunc("month", calendar_value), Date).label("month_start")
    columns = [month, func.count().label("source_rows")]
    if aggregation == "sum":
        measure = admitted.c.observed_value
        valid = (measure >= -_MEASURE_LIMIT) & (measure <= _MEASURE_LIMIT) & (measure == func.round(measure, 6))
        accepted = case((valid, measure), else_=None)
        columns += [func.sum(accepted).label("actual_sum"), (func.count() - func.count(measure)).label("null_measure_rows"),
                    (func.count(measure) - func.count(accepted)).label("invalid_measure_rows")]
    return select(*columns).group_by(month).order_by(month)


def decode_transaction_groups(groups: list[dict[str, Any]], *, aggregation: str, row_limit: int = MAX_TRANSACTION_ROWS):
    total = sum(group["source_rows"] for group in groups)
    if total > row_limit:
        raise TransactionReviewInputError(f"Transaction review exceeded {row_limit:,} source rows; narrow the period. No partial result was returned.")
    actuals, coverage = [], []
    for group in groups:
        month = group["month_start"].isoformat()[:7]
        source_rows = group["source_rows"]
        missing = group.get("null_measure_rows", 0)
        if group.get("invalid_measure_rows", 0):
            raise TransactionReviewInputError("SUM includes values outside supported finite magnitude or six-decimal precision. No comparison was returned.")
        value = source_rows if aggregation == "count" else None if missing else group["actual_sum"]
        if isinstance(value, Decimal):
            if not value.is_finite() or abs(value) > _MEASURE_LIMIT or value != value.quantize(Decimal("0.000001")):
                raise TransactionReviewInputError("Monthly SUM exceeds supported finite magnitude or precision.")
            value = format(value.quantize(Decimal("0.000001")), "f")
        actuals.append({"month": month, "actual": value})
        coverage.append({"month": month,"source_rows":source_rows,"null_measure_rows":missing if aggregation=="sum" else None,
                         "actual_withheld":bool(missing),"aggregate_row":len(actuals)})
    return actuals, coverage, total


async def fetch_transaction_groups(connection_string: str, *, schema: str, table_name: str, date_column: str,
                                   measure_column: str, aggregation: str, start: str, end: str):
    if not connection_string.startswith("postgresql+asyncpg://"):
        raise TransactionReviewInputError("Transaction review requires an explicitly selected PostgreSQL connection.")
    engine = create_async_engine(connection_string, poolclass=NullPool, connect_args={"timeout":5})
    try:
        async def run():
            async with engine.connect() as conn:
                await conn.execute(text("SET TRANSACTION READ ONLY"))
                await conn.execute(text("SET LOCAL statement_timeout = '8000ms'"))
                await conn.execute(text("SET LOCAL lock_timeout = '2000ms'"))
                base = (await conn.execute(text("SELECT 1 FROM information_schema.tables WHERE table_schema=:schema AND table_name=:name AND table_type='BASE TABLE' LIMIT 1"), {"schema":schema,"name":table_name})).scalar_one_or_none()
                if base is None:
                    raise TransactionReviewInputError("The selected base table was not found in the selected schema.")
                fields = await conn.run_sync(lambda sync: {field["name"]:field["type"] for field in inspect(sync).get_columns(table_name,schema=schema)})
                if date_column not in fields or (aggregation=="sum" and measure_column not in fields):
                    raise TransactionReviewInputError("The selected time or SUM field was not found in the selected table.")
                query = build_transaction_query(schema=schema,table_name=table_name,date_column=date_column,date_type=fields[date_column],measure_column=measure_column,measure_type=fields.get(measure_column),aggregation=aggregation,start=start,end=end)
                groups = [dict(row) for row in (await conn.execute(query)).mappings().all()]
                return groups, str(query.compile(dialect=conn.dialect)), type(fields[date_column]).__name__
        return await asyncio.wait_for(run(), timeout=12)
    finally:
        await engine.dispose()
