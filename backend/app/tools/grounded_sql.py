"""Conservative data-backed SQL admission and provider-offline query templates.

This is deliberately not a general natural-language-to-SQL implementation.
Only exact inspected identifiers, typed single-table sums/counts, and explicit
monthly grouping are supported offline. Unsupported business semantics abstain.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")
_NUMERIC = re.compile(r"^(?:int[248]?|integer|bigint|smallint|numeric|decimal|float[48]?|real|double precision)(?:\b|\()", re.I)
_TEMPORAL = re.compile(r"^(?:date|timestamp(?:tz)?|timestamptz|datetime)(?:\b|\()", re.I)


@dataclass(frozen=True)
class GroundedQuery:
    sql: str | None
    reason: str
    scope: str = ""


def _quoted_identifier(name: str) -> str:
    if not _IDENTIFIER.fullmatch(name):
        raise ValueError("Unsupported inspected identifier.")
    return '"' + name + '"'


def _table_parts(name: str) -> tuple[str, ...]:
    parts = tuple(name.split("."))
    if not 1 <= len(parts) <= 2 or not all(_IDENTIFIER.fullmatch(part) for part in parts):
        raise ValueError("Unsupported table identifier.")
    return parts


def _tables(schema: dict | None) -> dict[str, list[dict]]:
    if not isinstance(schema, dict) or not isinstance(schema.get("tables"), dict):
        return {}
    result = {}
    for name, info in schema["tables"].items():
        if not isinstance(name, str) or not isinstance(info, dict):
            continue
        try:
            _table_parts(name)
        except ValueError:
            continue
        columns = info.get("columns")
        if not isinstance(columns, list):
            continue
        result[name] = [c for c in columns if isinstance(c, dict)
                        and isinstance(c.get("name"), str) and _IDENTIFIER.fullmatch(c["name"])]
    return result


def _matches(text: str, name: str) -> bool:
    normalized = re.sub(r"[_\s]+", " ", name.casefold())
    return re.search(r"(?<!\w)" + re.escape(normalized) + r"(?!\w)", re.sub(r"[_\s]+", " ", text.casefold())) is not None


def build_grounded_query(question: str, schema: dict | None, max_rows: int) -> GroundedQuery:
    """Plan a narrow, deterministic SQL query or return an actionable abstention."""
    tables = _tables(schema)
    if not tables:
        return GroundedQuery(None, "No usable inspected database tables are available. Refresh the selected database schema.")
    if schema.get("truncated"):
        return GroundedQuery(None, "The inspected schema is incomplete. Select a smaller schema before offline analysis.")
    q = " ".join(question.casefold().split())
    if re.search(r"\b(?:target|forecast|predict|compare|growth|difference|why|cause|impact|where|exclude|excluding|filter|last|previous|current|this|next|between|since|before|after|quarter|year|week|daily|hour|distinct|average|median|ratio|margin|percentage|top|bottom)\b", q):
        return GroundedQuery(None, "The requested comparison, filter, time range, or business calculation needs a supported explicit query or an available model. No metric was guessed.")
    if re.search(r"\b(?:20\d{2}|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b", q):
        return GroundedQuery(None, "Offline date ranges are not supported by this template. No unfiltered metric was substituted.")
    monthly = bool(re.search(r"\b(?:monthly|by month|per month|each month|month by month)\b", q))
    row_count = bool(re.search(r"\b(?:count rows|row count|number of rows|count of rows)\b", q))
    explicit_tables = [name for name in tables if _matches(q, name) or _matches(q, name.split(".")[-1])]
    if len(explicit_tables) > 1:
        return GroundedQuery(None, "More than one inspected table matches the request. Name one table explicitly.")
    candidates = explicit_tables or list(tables)
    options: list[tuple[str, str | None, str | None]] = []
    for name in candidates:
        cols = tables[name]
        numeric = [c["name"] for c in cols if _NUMERIC.match(str(c.get("type", "")).strip())]
        temporal = [c["name"] for c in cols if _TEMPORAL.match(str(c.get("type", "")).strip())]
        measures = [] if row_count else [col for col in numeric if _matches(q, col)]
        # Exact evidence only. Never silently translate revenue into order amount,
        # gross/net revenue, profit, cost, or another unrelated numeric field.
        if not row_count and len(measures) != 1:
            continue
        periods = [col for col in temporal if _matches(q, col)]
        if monthly:
            if len(periods) > 1 or (not periods and len(temporal) != 1):
                continue
            period = periods[0] if periods else temporal[0]
        else:
            period = None
        if row_count and not explicit_tables and len(tables) != 1:
            continue
        options.append((name, measures[0] if measures else None, period))
    if len(options) != 1:
        return GroundedQuery(None, "No single unambiguous inspected table, typed measure, and date column match the question. Specify exact table, numeric metric and date column; no substitute value was used.")
    table, measure, period = options[0]
    if not row_count and not monthly and not re.search(r"\b(?:sum|total|aggregate|aggregated)\b", q):
        return GroundedQuery(None, "Offline numeric analysis requires an explicit sum or monthly aggregation request.")
    if re.search(r"\b(?:by|per)\s+(?!month\b)", q):
        return GroundedQuery(None, "Offline grouping supports calendar month only; no other dimension was silently discarded.")
    parts = _table_parts(table)
    if len(parts) == 1:
        # PostgreSQL inspector collects public only; don't let role search_path
        # accidentally resolve a same-named table in another schema.
        parts = ("public", *parts)
    qualified = ".".join(_quoted_identifier(part) for part in parts)
    metric = "COUNT(*)" if row_count else f"SUM(t.{_quoted_identifier(measure)})"
    label = "row_count" if row_count else "metric_value"
    limit = max(1, min(int(max_rows), 10000))
    if period:
        sql = (f"SELECT date_trunc('month', t.{_quoted_identifier(period)}) AS period, "
               f"{metric} AS {label} FROM {qualified} AS t "
               f"WHERE t.{_quoted_identifier(period)} IS NOT NULL GROUP BY 1 ORDER BY 1 ASC LIMIT {limit}")
        scope = f"{table}.{measure or '*'}; calendar-month grouping using {period}; non-null dates only; at most {limit} returned periods"
    else:
        sql = f"SELECT {metric} AS {label} FROM {qualified} AS t"
        scope = f"{table}.{measure or '*'}; all rows; no inferred filters"
    return GroundedQuery(sql, "", scope)


def data_query_reason(sql: str, schema: dict | None = None) -> str:
    """Reject constant-only or non-inspected analytical outputs via parsed scope."""
    try:
        statement = sqlglot.parse_one(sql, dialect="postgres")
        scopes = [(scope, list(scope.selected_sources.values())) for scope in traverse_scope(statement)]
    except Exception:
        return "The query could not be inspected for data provenance."
    allowed = _tables(schema)
    if schema is not None and not allowed:
        return "No inspected table is available for this query."
    physical = []
    for scope, selected in scopes:
        for _node, source in selected:
            if isinstance(source, exp.Table):
                name = ".".join(part for part in (source.db, source.name) if part)
                physical.append(name)
                # The inspector enumerates public tables by unqualified name.
                if schema is not None and not any(
                    name == candidate or (candidate == source.name and source.db in ("", "public"))
                    or (not source.db and candidate == f"public.{source.name}") for candidate in allowed
                ):
                    return "The query refers to a table outside the inspected database schema."
        if isinstance(scope.expression, exp.Select):
            projections = scope.expression.expressions
            # Fail closed on SELECT 1/CAST(1...) even when given aliases, nested
            # CTEs, UNIONs, or a real FROM relation. COUNT(1/*/) is row evidence.
            if not any(p.find(exp.Column) or p.find(exp.Star) or p.find(exp.Count) for p in projections):
                return "The query projects only constant or unsupported expressions, not analytical data."
            for projection in projections:
                if not (projection.find(exp.Column) or projection.find(exp.Star) or projection.find(exp.Count)):
                    # Static text labels can accompany actual data, but a
                    # numeric placeholder must never appear as a result metric.
                    if any(literal.is_number for literal in projection.find_all(exp.Literal)):
                        return "The query projects a static numeric value alongside data, not a verified metric."
    if not physical:
        return "The query has no inspected source table; a constant is not a business metric."
    return ""


def evidence_narrative(results: list[dict], provider_unavailable: bool = False) -> str:
    """Describe returned values only; never promote a failed plan to an answer."""
    lines = []
    if provider_unavailable:
        lines.append("The model provider is unavailable. This response uses bounded database evidence only.")
    successes = [r for r in results if r.get("success") and r.get("rows")]
    if not successes:
        if any(r.get("success") for r in results):
            lines.append("The query returned no rows. There is insufficient data to answer the business question.")
        else:
            lines.append("No successful database result was obtained. There is insufficient evidence to answer the question.")
        reasons = [str(r.get("error", ""))[:300] for r in results if r.get("error")]
        if reasons:
            lines.append(reasons[0])
        return " ".join(lines)
    for result in successes[:2]:
        rows = result["rows"]
        columns = result.get("columns", [])[:5]
        if result.get("generation_scope"):
            lines.append(f"Scope: {result['generation_scope']}.")
        lines.append(f"Observed {result.get('row_count', len(rows))} returned row(s).")
        for row in rows[:3]:
            if not isinstance(row, dict):
                continue
            values = ", ".join(
                f"{col}: {'missing (NULL)' if row.get(col) is None else str(row.get(col)).replace(chr(10), ' ')[:80]}"
                for col in columns
            )
            lines.append(values + ".")
        if len(rows) > 3:
            lines.append("See the result table for the other returned rows.")
    if any(not r.get("success") for r in results):
        lines.append("Some requested query steps did not succeed; conclusions are limited to the successful rows.")
    lines.append("These are observed values, not evidence of a cause or forecast.")
    return " ".join(lines)
