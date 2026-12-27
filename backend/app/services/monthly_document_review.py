"""Explicit, bounded actuals/target CSV review; no model or generated SQL."""
from __future__ import annotations

import asyncio
import calendar
import csv
import hashlib
import io
import re
from datetime import date
from decimal import Decimal
from pathlib import PurePath
from typing import Any

from sqlalchemy import Date, Numeric, Float, Integer, String, column, inspect, select, table, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.specialists.monthly_business_review import MAX_MONTHS, monthly_business_review, _month_number
from app.services.monthly_transaction_actuals import MAX_TRANSACTION_ROWS, TRANSACTION_CALENDAR, TransactionReviewInputError, decode_transaction_groups, fetch_transaction_groups

MAX_CSV_BYTES = 64 * 1024
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}\Z")
_READS = asyncio.Semaphore(2)


class MonthlyReviewInputError(ValueError):
    """Safe public validation error; never includes a connection string."""


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise MonthlyReviewInputError("Choose an ordinary SQL identifier of at most 63 characters from the inspected schema.")
    return value


def _range(start: str, end: str) -> tuple[int, int]:
    try:
        first, last = _month_number(start), _month_number(end)
    except ValueError as exc:
        raise MonthlyReviewInputError(str(exc)) from exc
    if first > last or last - first + 1 > MAX_MONTHS:
        raise MonthlyReviewInputError(f"Choose a valid review range of at most {MAX_MONTHS} calendar months.")
    return first, last


def parse_target_csv(content: bytes, month_column: str, target_column: str, start: str, end: str) -> list[dict]:
    first, last = _range(start, end)
    if not content or len(content) > MAX_CSV_BYTES:
        raise MonthlyReviewInputError("A nonempty target CSV of at most 64 KiB is required.")
    if not month_column.strip() or not target_column.strip() or month_column == target_column or max(len(month_column),len(target_column)) > 128:
        raise MonthlyReviewInputError("Choose distinct target CSV headers of at most 128 characters.")
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")), strict=True)
        headings = reader.fieldnames or []
        if len(headings) != len(set(headings)) or not {month_column, target_column}.issubset(headings):
            raise MonthlyReviewInputError("The target CSV must have unique headers including the selected month and target columns.")
        rows = []
        for idx, row in enumerate(reader, start=1):
            if idx > MAX_MONTHS or None in row or any(val is None for val in row.values()):
                raise MonthlyReviewInputError("Target CSV must contain complete rows and at most 120 monthly records.")
            month = row[month_column]
            try:
                month_index = _month_number(month)
            except ValueError as exc:
                raise MonthlyReviewInputError(str(exc)) from exc
            if not first <= month_index <= last:
                raise MonthlyReviewInputError("The target CSV contains months outside the selected review period; filter it explicitly.")
            value = row[target_column]
            rows.append({"month": month, "target": value if value != "" else None})
    except (UnicodeError, csv.Error) as exc:
        raise MonthlyReviewInputError("Upload a well-formed UTF-8 target CSV.") from exc
    if not rows:
        raise MonthlyReviewInputError("The target CSV contains no records.")
    # Validate CSV metric grain/values before querying the selected database.
    try:
        monthly_business_review([], rows, start_month=start, end_month=end)
    except ValueError as exc:
        raise MonthlyReviewInputError(str(exc)) from exc
    return rows


def _selection_metadata(conn, *, schema: str, table_name: str, month_column: str, actual_column: str):
    inspector = inspect(conn)
    # Only named base tables. No arbitrary query, views or materialized views.
    if conn.dialect.name == "postgresql":
        base_table = conn.execute(text("SELECT 1 FROM information_schema.tables WHERE table_schema = :schema AND table_name = :name AND table_type = 'BASE TABLE' LIMIT 1"), {"schema":schema, "name":table_name}).scalar_one_or_none()
    else:
        base_table = table_name in inspector.get_table_names(schema=schema)
    if not base_table:
        raise MonthlyReviewInputError("The selected base table was not found in the selected schema.")
    fields = {field["name"]: field["type"] for field in inspector.get_columns(table_name, schema=schema)}
    if month_column not in fields or actual_column not in fields:
        raise MonthlyReviewInputError("The selected month and actual fields were not found in the selected table.")
    month_type, actual_type = fields[month_column], fields[actual_column]
    if not isinstance(month_type, (Date, String)) or not isinstance(actual_type, (Integer, Numeric, Float)):
        raise MonthlyReviewInputError("Month must be a text YYYY-MM field or first-of-month DATE; actual must be a numeric field.")
    return month_type, actual_type


async def read_monthly_actuals(connection_string: str, *, schema: str, table_name: str, month_column: str,
                               actual_column: str, start: str, end: str) -> tuple[list[dict], dict]:
    """Read one caller-selected monthly table. Production callers gate PostgreSQL only."""
    schema, table_name, month_column, actual_column = map(_identifier, (schema, table_name, month_column, actual_column))
    if schema.lower().startswith("pg_") or schema.lower() == "information_schema" or month_column == actual_column:
        raise MonthlyReviewInputError("Select a non-system schema and distinct month and metric fields.")
    _range(start, end)
    dialect = make_url(connection_string).get_backend_name()
    if dialect not in {"postgresql", "sqlite"}:
        raise MonthlyReviewInputError("Monthly actuals require a supported read-only database dialect.")
    engine = create_async_engine(connection_string, poolclass=NullPool, connect_args={"timeout":5} if dialect == "postgresql" else {})
    try:
        async def run():
            async with engine.connect() as conn:
                if dialect == "postgresql":
                    await conn.execute(text("SET TRANSACTION READ ONLY"))
                    await conn.execute(text("SET LOCAL statement_timeout = '8000ms'"))
                    await conn.execute(text("SET LOCAL lock_timeout = '2000ms'"))
                else:
                    await conn.execute(text("PRAGMA query_only=ON"))
                month_type, actual_type = await conn.run_sync(lambda sync: _selection_metadata(
                    sync, schema=schema, table_name=table_name, month_column=month_column, actual_column=actual_column))
                # SQLAlchemy Core only compiles validated identifiers and bound date values.
                selected = table(table_name, column(month_column, month_type), column(actual_column, actual_type), schema=schema)
                period, metric = selected.c[month_column], selected.c[actual_column]
                is_date = isinstance(month_type, Date)
                lower = date.fromisoformat(start + "-01") if is_date else start
                end_year, end_month = map(int, end.split("-"))
                upper = date(end_year, end_month, calendar.monthrange(end_year, end_month)[1]) if is_date else end + "\uffff"
                query = select(period, metric).where(period >= lower, period <= upper).order_by(period).limit(MAX_MONTHS + 1)
                result = await conn.execute(query)
                fetched = result.fetchall()
                if len(fetched) > MAX_MONTHS:
                    raise MonthlyReviewInputError("Too many actual rows for monthly grain; aggregate to one row per month first.")
                rows = []
                for raw_month, value in fetched:
                    if isinstance(raw_month, date):
                        if raw_month.day != 1:
                            raise MonthlyReviewInputError("DATE actuals must use first-of-month labels, not daily observations.")
                        month = raw_month.strftime("%Y-%m")
                    else:
                        month = raw_month
                    # Numeric values returned by PostgreSQL may be Decimals. Keep exact form for the specialist.
                    if isinstance(value, Decimal):
                        if not value.is_finite() or abs(value) > Decimal("1000000000000") or value != value.quantize(Decimal("0.000001")):
                            raise MonthlyReviewInputError("Actual values must be finite, within the supported range and have at most six decimal places.")
                        value = format(value.quantize(Decimal("0.000001")), "f")
                    rows.append({"month": month, "actual": value})
                return rows, {"schema":schema, "table":table_name, "month_column":month_column, "actual_column":actual_column,
                              "start_month":start, "end_month":end, "row_limit":MAX_MONTHS + 1,
                              "query_template":str(query.compile(dialect=conn.dialect)),
                              "read_mode":"read_only_transaction", "snapshot":"Rows observed during this request; not an immutable historical snapshot."}
        async with _READS:
            return await asyncio.wait_for(run(), timeout=12)
    finally:
        await engine.dispose()


def validate_actual_selection(*, schema: str, table_name: str, month_column: str, actual_column: str,
                              aggregation: str, calendar_timezone: str, confirm_transaction_rows: bool,
                              start: str, end: str) -> None:
    schema, table_name, month_column = map(_identifier, (schema, table_name, month_column))
    if schema.lower().startswith("pg_") or schema.lower()=="information_schema":
        raise MonthlyReviewInputError("Select a non-system schema.")
    _range(start,end)
    if aggregation not in {"monthly","sum","count"}:
        raise MonthlyReviewInputError("Choose monthly actuals, SUM transactions or COUNT source rows.")
    if aggregation=="count":
        if actual_column:
            raise MonthlyReviewInputError("COUNT counts source rows, not distinct entities; leave the actual column empty.")
    elif _identifier(actual_column)==month_column:
        raise MonthlyReviewInputError("Select distinct time and metric fields.")
    if aggregation!="monthly":
        if calendar_timezone!=TRANSACTION_CALENDAR or not confirm_transaction_rows:
            raise MonthlyReviewInputError("Confirm UTC calendar, one source row per intended transaction, and matching metric scope, unit and currency.")
        if end=="9999-12":
            raise MonthlyReviewInputError("Transaction review must end before 9999-12.")
    elif calendar_timezone or confirm_transaction_rows:
        raise MonthlyReviewInputError("Transaction calendar and row confirmation apply only to SUM or COUNT mode.")


async def read_transaction_actuals(connection_string: str, *, schema: str, table_name: str, month_column: str,
                                   actual_column: str, start: str, end: str, aggregation: str):
    try:
        async with _READS:
            groups, template, time_type = await fetch_transaction_groups(connection_string,schema=schema,table_name=table_name,
                date_column=month_column,measure_column=actual_column,aggregation=aggregation,start=start,end=end)
        rows, coverage, total = decode_transaction_groups(groups,aggregation=aggregation)
    except TransactionReviewInputError as exc:
        raise MonthlyReviewInputError(str(exc)) from exc
    return rows, {"schema":schema,"table":table_name,"month_column":month_column,"actual_column":actual_column,
        "start_month":start,"end_month":end,"row_limit":MAX_TRANSACTION_ROWS,"query_template":template,
        "read_mode":"read_only_transaction","snapshot":"Aggregates observed during this request; not an immutable historical snapshot.",
        "aggregation":aggregation,"calendar_timezone":TRANSACTION_CALENDAR,"time_field_type":time_type,
        "source_rows":total,"monthly_row_counts":coverage,
        "row_reference":"Actual row references identify ordered month aggregates, not transaction records.",
        "range_policy":"Inclusive first calendar month start; exclusive start of month after the last month, UTC.",
        "null_timestamp_policy":"Null timestamps cannot be assigned to a month and are excluded; their number is not measured.",
        "duplicate_policy":"Every selected source row contributes once; no entity deduplication or joins.",
        "null_measure_policy":"SUM: any null measure withholds that month's actual; COUNT counts every selected source row."}


async def execute_monthly_review(connection_string: str, content: bytes, *, filename: str, connection_id: str,
                                 schema: str, table_name: str, month_column: str, actual_column: str,
                                 csv_month_column: str, csv_target_column: str, start: str, end: str,
                                 metric_name: str, unit: str, aggregation: str = "monthly", calendar_timezone: str = "",
                                 confirm_transaction_rows: bool = False) -> dict[str, Any]:
    if not metric_name.strip() or not unit.strip() or max(len(metric_name), len(unit)) > 128:
        raise MonthlyReviewInputError("Provide the common metric name and unit (up to 128 characters each).")
    validate_actual_selection(schema=schema,table_name=table_name,month_column=month_column,actual_column=actual_column,
        aggregation=aggregation,calendar_timezone=calendar_timezone,confirm_transaction_rows=confirm_transaction_rows,start=start,end=end)
    targets = parse_target_csv(content,csv_month_column,csv_target_column,start,end)
    if aggregation=="monthly":
        actual, query_evidence = await read_monthly_actuals(connection_string,schema=schema,table_name=table_name,month_column=month_column,actual_column=actual_column,start=start,end=end)
    else:
        actual, query_evidence = await read_transaction_actuals(connection_string,schema=schema,table_name=table_name,month_column=month_column,actual_column=actual_column,start=start,end=end,aggregation=aggregation)
    try:
        result = monthly_business_review(actual, targets, start_month=start, end_month=end)
    except ValueError as exc:
        raise MonthlyReviewInputError(str(exc)) from exc
    if aggregation!="monthly":
        result["evidence"]["row_reference"]="Actual references identify one-based aggregate rows; targets identify one-based supplied CSV records."
        result["interpretation"].extend(["Null timestamps are excluded and not counted; months without source rows are missing, not zero.","SUM with any null measure is withheld. No inferred deduplication, filters, currency conversion or joins."])
    comparable = result["coverage"]["comparable_months"]
    availability = "ready" if comparable else "insufficient_overlap"
    return {
        "status": availability,
        "artifact": {"kind":"monthly_business_review", "title":"Monthly actuals vs targets", "data":result},
        "source_evidence": {"metric_name":metric_name.strip(), "unit":unit.strip(), "comparison_definition":("User confirmed matching metric, scope, monthly grain and unit." if aggregation=="monthly" else "User confirmed UTC calendar, matching metric scope, unit/currency and each source row representing one intended transaction; no deduplication."),
                            "actual": {"connection_id":connection_id, **query_evidence},
                            "target": {"filename":PurePath(filename.replace("\\", "/")).name[:255], "sha256":hashlib.sha256(content).hexdigest(),
                                       "byte_size":len(content), "month_column":csv_month_column, "target_column":csv_target_column,
                                       "input_rows":len(targets), "row_reference":"One-based data record after header."}},
        "limitations": [("Only one explicitly selected monthly table and one supplied CSV were read." if aggregation=="monthly" else "Only one explicitly selected transaction table and one supplied monthly target CSV were read."),
                        "The review does not establish causal drivers, forecasts, independently verified unit equivalence or source completeness.",
                        "No Drive files or unrelated SQL were queried; no data or review was persisted by this endpoint."],
    }
