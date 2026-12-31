"""Pure constrained metric authoring. Input is retained server capture metadata, never SQL."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
import hashlib
import json
import re

from sqlglot import exp
from metrictrace_sdk.core import validate_metric_sql

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}\Z")
_NUMERIC = {"smallint", "integer", "bigint", "numeric", "decimal"}
_TEXT = {"text", "character", "character varying"}


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


@dataclass(frozen=True)
class Scope:
    schema: str
    table: str
    grain: str
    report_start: str
    report_end: str

    def validate(self) -> None:
        if not all(_IDENT.fullmatch(x) for x in (self.schema, self.table)):
            raise ValueError("Unsupported captured identifier")
        if not self.grain.strip() or len(self.grain) > 160:
            raise ValueError("Describe the reporting grain")
        first, last = date.fromisoformat(self.report_start), date.fromisoformat(self.report_end)
        if first.isoformat() != self.report_start or last.isoformat() != self.report_end or first > last:
            raise ValueError("Invalid reporting interval")


@dataclass(frozen=True)
class Template:
    aggregate: str
    column: str | None = None
    filter_column: str | None = None
    filter_value: str | None = None


def render_template(scope: Scope, template: Template, captured_schema: dict, unit: str, currency: str | None) -> str:
    """Generate one scalar SELECT from a deliberately tiny validated template."""
    scope.validate()
    tables = captured_schema.get("tables")
    if not isinstance(tables, list):
        raise ValueError("Captured PostgreSQL schema is required")
    if any(not isinstance(t, dict) or not isinstance(t.get("table"), str) for t in tables):
        raise ValueError("Captured table metadata is incomplete")
    matching = [t for t in tables if t.get("schema") == scope.schema and t["table"] == scope.table]
    sql_name = scope.table.lower()
    if len(matching) != 1 or sum(t["table"].lower() == sql_name for t in tables) != 1:
        raise ValueError("Captured table is unavailable or ambiguous")
    raw = matching[0].get("columns")
    if not isinstance(raw, list) or any(not isinstance(c, dict) for c in raw):
        raise ValueError("Captured column metadata is incomplete")
    names = [c.get("column_name") for c in raw]
    if any(not isinstance(n, str) for n in names) or len({n.lower() for n in names}) != len(names):
        raise ValueError("Captured column names are unavailable or ambiguous")
    columns = {c["column_name"]: c.get("data_type") for c in raw}
    def checked(name: str | None, types: set[str]) -> exp.Column:
        if not isinstance(name, str) or not _IDENT.fullmatch(name) or columns.get(name) not in types:
            raise ValueError("Column unavailable or incompatible with the template")
        return exp.column(name, quoted=True)

    if template.aggregate == "count" and template.column is None and unit == "count" and currency is None:
        aggregate = exp.Count(this=exp.Star())
    elif template.aggregate == "sum" and isinstance(unit, str) and 0 < len(unit) <= 64 and unit.strip() == unit and unit != "count":
        if currency is not None and (not re.fullmatch(r"[A-Z]{3}", currency) or unit != currency):
            raise ValueError("Currency and unit must agree")
        aggregate = exp.Sum(this=checked(template.column, _NUMERIC))
    else:
        raise ValueError("Use count rows or sum an exact numeric column with an explicit unit")
    query = exp.select(aggregate).from_(exp.Table(this=exp.to_identifier(sql_name, quoted=True)))
    if template.filter_column is not None or template.filter_value is not None:
        value = template.filter_value
        if not isinstance(value, str) or not 0 < len(value) <= 120 or any(ord(ch) < 32 for ch in value) or ";" in value:
            raise ValueError("Filter must be a bounded text value")
        query = query.where(exp.EQ(this=checked(template.filter_column, _TEXT), expression=exp.Literal.string(value)))
    return validate_metric_sql(query.sql(dialect="duckdb"), {sql_name})
