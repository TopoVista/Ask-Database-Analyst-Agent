"""Conservative data-backed SQL admission and provider-offline query templates.

This is deliberately not a general natural-language-to-SQL implementation.
Only exact inspected identifiers, typed single-table sums/counts, bounded
explicit calendar periods and one named categorical grouping are supported.
Unsupported business semantics abstain.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")
_NUMERIC = re.compile(r"^(?:int[248]?|integer|bigint|smallint|numeric|decimal|float[48]?|real|double precision)(?:\b|\()", re.I)
_TEMPORAL = re.compile(r"^(?:date|timestamp(?:tz)?|timestamptz|datetime)(?:\b|\()", re.I)
_CATEGORICAL = re.compile(r"^(?:text|varchar|char|character varying|character|bpchar|boolean|bool)(?:\b|\()", re.I)
_UNIT_COLUMNS = {"currency", "currency_code", "currency_id", "currency_iso", "currency_symbol", "currency_iso_code", "unit", "unit_code", "measurement_unit", "unit_of_measure", "uom", "uom_code"}
_MONTH_TOKEN = r"(?P<{name}>[0-9]{{4}}-[0-9]{{2}})(?![\w-])"
_RANGE_PATTERNS = (
    re.compile(r"\bfrom\s+" + _MONTH_TOKEN.format(name="start") + r"\s+(?:through|to)\s+" + _MONTH_TOKEN.format(name="end")),
    re.compile(r"\bbetween\s+" + _MONTH_TOKEN.format(name="start") + r"\s+and\s+" + _MONTH_TOKEN.format(name="end")),
    re.compile(r"\b(?:for|during|in)\s+" + _MONTH_TOKEN.format(name="start")),
)
_MAX_MONTHS = 120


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


def _calendar_range(q: str) -> tuple[str, tuple[date, date] | None]:
    """Remove one explicit month range, returning a validated half-open interval."""
    matches = [match for pattern in _RANGE_PATTERNS for match in pattern.finditer(q)]
    if not matches:
        return q, None
    if len(matches) != 1:
        raise ValueError("Choose one explicit calendar month range only.")
    match = matches[0]
    first = match.group("start")
    last = match.groupdict().get("end") or first
    try:
        start = date.fromisoformat(first + "-01")
        inclusive_end = date.fromisoformat(last + "-01")
        if not 1900 <= start.year <= 2099 or not 1900 <= inclusive_end.year <= 2099:
            raise ValueError()
        month_count = (inclusive_end.year - start.year) * 12 + inclusive_end.month - start.month + 1
        if not 1 <= month_count <= _MAX_MONTHS:
            raise ValueError()
        end = date(inclusive_end.year + (inclusive_end.month == 12), inclusive_end.month % 12 + 1, 1)
    except ValueError as exc:
        raise ValueError("Choose valid ascending YYYY-MM months (1900–2099), no more than 120 inclusive months.") from exc
    return (q[:match.start()] + " " + q[match.end():]).strip(), (start, end)


def _grouping(q: str) -> tuple[str, bool, str | None]:
    """Accept calendar month and at most one named column, no free-form expression."""
    monthly = bool(re.search(r"\b(?:monthly|by month|per month|each month|month by month)\b", q))
    # Search one grouping clause; calendar month is a grain, not an extra
    # arbitrary category. "monthly ... by region" and "by month and region" work.
    clauses = list(re.finditer(r"\b(?:group\s+by|by|per)\s+([^,.;?!]+?)(?=\s+(?:from|using|in|on|for|with)\b|[,.?!;]|$)", q))
    dimensions = []
    spans = []
    for clause in clauses:
        # A comma after a group clause might introduce another category; never
        # silently discard it even if the first name matched.
        if re.match(r"\s*,\s*\w", q[clause.end():]):
            raise ValueError("Comma-separated grouping or trailing clauses are not supported. Choose one category.")
        phrase = clause.group(1).strip()
        if phrase == "month":
            monthly = True
        elif phrase.startswith("month and "):
            monthly = True
            dimensions.append(phrase[len("month and "):].strip())
        else:
            dimensions.append(phrase)
        spans.append(clause.span())
    if len(dimensions) > 1 or (dimensions and not re.fullmatch(r"[a-z_][a-z0-9_]*(?: [a-z0-9_]+)*", dimensions[0])):
        raise ValueError("Choose at most one exact categorical grouping column, optionally with calendar month.")
    if dimensions and re.search(r"\b(?:and|or|then)\b", dimensions[0]):
        raise ValueError("Multiple grouping dimensions are not supported. Choose one exact categorical column.")
    remainder = q
    for a, b in reversed(spans):
        remainder = remainder[:a] + " " + remainder[b:]
    return remainder, monthly, dimensions[0] if dimensions else None


def _is_zoned(typ: str) -> bool:
    normalized = typ.casefold().strip()
    return normalized.startswith("timestamptz") or "with time zone" in normalized


def build_grounded_query(question: str, schema: dict | None, max_rows: int) -> GroundedQuery:
    """Plan an explicit deterministic query or return an actionable abstention."""
    tables = _tables(schema)
    if not tables:
        return GroundedQuery(None, "No usable inspected database tables are available. Refresh the selected database schema.")
    if schema.get("truncated"):
        return GroundedQuery(None, "The inspected schema is incomplete. Select a smaller schema before offline analysis.")
    q = " ".join(question.casefold().split())
    try:
        q, calendar_range = _calendar_range(q)
        q, monthly, dimension_phrase = _grouping(q)
    except ValueError as exc:
        return GroundedQuery(None, str(exc))
    unsupported = r"\b(?:target|forecast|predict|compare|growth|difference|why|cause|impact|where|exclude|excluding|include|including|filter|last|previous|current|this|next|between|since|before|after|until|quarter|year|week|daily|hour|distinct|average|median|ratio|margin|percentage|top|bottom|highest|lowest|largest|smallest|rank|ranking|join|combine|merge|union|sort|cancelled|canceled|completed|paid|unpaid|pending)\b"
    if re.search(unsupported, q) or re.search(r"\b(?:order|sort)\s+by\b|\b(?:top|bottom|rank|highest|lowest|where|target|join)\b", question.casefold()):
        return GroundedQuery(None, "The request includes an unsupported comparison, filter, time range, rank, join, or business calculation. No metric was guessed.")
    # Explicit range and grouping were removed above. These residual terms
    # often indicate a filter or extra metric, which must not be ignored.
    remaining = re.sub(r"\bin utc\b|\bdatabase only\b", "", q)
    if re.search(r"\b(?:for|during|in|with|without|except|only|and|or)\b|[$€£₹%]|\b(?:usd|eur|gbp|inr|jpy|cad|aud|rupees|dollars|currency conversion)\b", remaining):
        return GroundedQuery(None, "An additional filter, unit, or metric is not supported by this offline template. No requested condition was ignored.")
    if re.search(r"\b(?:19\d{2}|20\d{2}|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b", q):
        return GroundedQuery(None, "Use an exact calendar month range: from YYYY-MM through YYYY-MM, or for YYYY-MM. No unfiltered metric was substituted.")
    for reference in re.finditer(r"\bfrom\s+([a-z_][a-z0-9_$.]*)", remaining):
        if not any(reference.group(1) in {name.casefold(), name.split(".")[-1].casefold()} for name in tables):
            return GroundedQuery(None, "An explicit FROM clause must name one inspected table or a supported YYYY-MM range.")
    explicit_dates = [reference.group(1) for reference in re.finditer(r"\busing\s+([a-z_][a-z0-9_$]*)", remaining)]
    if len(explicit_dates) > 1 or any(not any(
        requested == col["name"].casefold() and _TEMPORAL.match(str(col.get("type", "")))
        for cols in tables.values() for col in cols
    ) for requested in explicit_dates):
        return GroundedQuery(None, "An explicit USING clause must name one inspected calendar date column.")
    if explicit_dates and not (monthly or calendar_range):
        return GroundedQuery(None, "A named date column requires an explicit monthly grain or calendar range.")
    row_count = bool(re.search(r"\b(?:count rows|row count|number of rows|count of rows)\b", q))
    # Count requests name a physical inspected table, not a guessed column or
    # implied business entity. Only this complete, bounded phrase is accepted.
    count_phrase = " ".join(re.sub(r"\busing\s+[a-z_][a-z0-9_$]*\b", "", remaining).split()).rstrip("?.!")
    named_count = re.fullmatch(
        r"(?:please )?(?:(?:show(?: me)?|give me|tell me) )?(?:the )?(?:monthly )?"
        r"(?:count(?: of)?|number of|how many) (?P<table>[a-z_][a-z0-9_$.]*(?: [a-z0-9_]+)*)",
        count_phrase,
    )
    if named_count and not row_count:
        requested = named_count.group("table").replace("_", " ")
        matched = [name for name in tables
                   if requested == name.casefold().replace("_", " ")
                   or ("." not in requested and requested == name.split(".")[-1].casefold().replace("_", " "))]
        if len(matched) != 1:
            return GroundedQuery(None, "Name one exact inspected table to count its rows. No entity or distinct-count assumption was made.")
        row_count = True
        explicit_tables = matched
    else:
        if not row_count and re.search(r"\b(?:count|number of|how many)\b", q):
            return GroundedQuery(None, "Offline counts require one exact table or an explicit row count; no sum was substituted.")
        explicit_tables = [name for name in tables if _matches(q, name) or _matches(q, name.split(".")[-1])]
    if len(explicit_tables) > 1:
        return GroundedQuery(None, "More than one inspected table matches the request. Name one table explicitly.")
    candidates = explicit_tables or list(tables)
    options = []
    for name in candidates:
        cols = tables[name]
        numeric = [c["name"] for c in cols if _NUMERIC.match(str(c.get("type", "")).strip())]
        temporal = [c for c in cols if _TEMPORAL.match(str(c.get("type", "")).strip())]
        measures = [] if row_count else [col for col in numeric if _matches(q, col)]
        if not row_count and len(measures) != 1:
            continue
        periods = [col for col in temporal if _matches(q, col["name"])]
        if explicit_dates:
            if not any(col["name"].casefold() == explicit_dates[0] for col in temporal):
                continue
            periods = [col for col in temporal if col["name"].casefold() == explicit_dates[0]]
        if monthly or calendar_range:
            if len(periods) > 1 or (not periods and len(temporal) != 1):
                continue
            period = periods[0] if periods else temporal[0]
        else:
            period = None
        dimension = None
        if dimension_phrase:
            matching = [c for c in cols if _CATEGORICAL.match(str(c.get("type", "")).strip())
                        and c["name"].casefold().replace("_", " ") == dimension_phrase.replace("_", " ")]
            if len(matching) != 1:
                continue
            dimension = matching[0]
        if row_count and not explicit_tables and len(tables) != 1:
            continue
        options.append((name, measures[0] if measures else None, period, dimension, cols))
    if len(options) != 1:
        return GroundedQuery(None, "No single unambiguous inspected table, typed measure/date and named categorical column match the question. Specify exact fields; no substitute value was used.")
    table, measure, period, dimension, cols = options[0]
    if not row_count and not monthly and not re.search(r"\b(?:sum|total|aggregate|aggregated)\b", q):
        return GroundedQuery(None, "Offline numeric analysis requires an explicit sum or monthly aggregation request.")
    if not row_count:
        unit_fields = [c for c in cols if c["name"].casefold() in _UNIT_COLUMNS
                       or c["name"].casefold().endswith(("_currency", "_currency_code", "_unit", "_unit_code"))]
        if unit_fields and (len(unit_fields) != 1 or not dimension or dimension["name"] != unit_fields[0]["name"] or unit_fields[0].get("nullable", True)):
            return GroundedQuery(None, "This table contains possible currency/unit fields. A safe sum requires grouping the one explicitly named non-null unit field or a separately defined metric; units were not mixed.")
    utc = bool(period and _is_zoned(str(period.get("type", ""))))
    if utc and not re.search(r"\butc\b", question.casefold()):
        return GroundedQuery(None, "The selected timestamp includes time zones; explicitly request UTC calendar months. No time zone was inferred.")
    parts = _table_parts(table)
    if len(parts) == 1:
        parts = ("public", *parts)
    qualified = ".".join(_quoted_identifier(part) for part in parts)
    metric = "COUNT(*)" if row_count else f"SUM(t.{_quoted_identifier(measure)})"
    label = "row_count" if row_count else "metric_value"
    limit = max(1, min(int(max_rows), 10000))
    fields = []
    conditions = []
    descriptions = [f"{table}.{measure or '*'}"]
    if period:
        time_expr = f"t.{_quoted_identifier(period['name'])}"
        if monthly:
            calendar_expr = f"{time_expr} AT TIME ZONE 'UTC'" if utc else time_expr
            fields.append(f"date_trunc('month', {calendar_expr}) AS period")
            conditions.append(f"{time_expr} IS NOT NULL")
            descriptions.append(f"calendar-month grouping using {period['name']}" + (" in UTC" if utc else ""))
        if calendar_range:
            first, end = calendar_range
            if utc:
                lower = f"TIMESTAMPTZ '{first.isoformat()} 00:00:00+00'"
                upper = f"TIMESTAMPTZ '{end.isoformat()} 00:00:00+00'"
            else:
                lower = f"DATE '{first.isoformat()}'"
                upper = f"DATE '{end.isoformat()}'"
            conditions += [f"{time_expr} >= {lower}", f"{time_expr} < {upper}"]
            descriptions.append(f"explicit period {first.isoformat()} inclusive to {end.isoformat()} exclusive using {period['name']}" + (" in UTC" if utc else ""))
        descriptions.append("non-null dates only")
    if dimension:
        fields.append(f"t.{_quoted_identifier(dimension['name'])} AS dimension")
        descriptions.append(f"grouped by {dimension['name']}; null category kept distinct")
    grain = len(fields)
    fields.append(f"{metric} AS {label}")
    sql = f"SELECT {', '.join(fields)} FROM {qualified} AS t"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    if grain:
        ordinals = ", ".join(str(i) for i in range(1, grain + 1))
        sql += f" GROUP BY {ordinals} ORDER BY " + ", ".join(f"{i} ASC NULLS LAST" for i in range(1, grain + 1))
        sql += f" LIMIT {limit}"
        descriptions.append(f"one row per observed grain; at most {limit} returned groups, possibly partial if the cap is reached")
    if not period and not dimension:
        descriptions.append("all rows; no inferred filters")
    return GroundedQuery(sql, "", "; ".join(descriptions))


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
