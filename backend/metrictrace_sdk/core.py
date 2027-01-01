"""Dependency-light deterministic computation shared by Lite and Platform."""
from __future__ import annotations
from decimal import Decimal

# SQLGlot parses some bare DuckDB keywords as unqualified columns.
_SESSION_KEYWORDS = {
    "localtime", "localtimestamp", "current_catalog", "current_role", "current_schema",
    "current_user", "session_user", "user",
}
_VOLATILE_FUNCTIONS = _SESSION_KEYWORDS | {
    "rand", "random", "setseed", "uuid", "gen_random_uuid", "uuidv4", "uuidv7",
    "nextval", "currval", "lastval",
    "now", "today", "current_date", "current_time", "current_timestamp",
    "current_localtime", "current_localtimestamp", "get_current_time", "get_current_timestamp",
    "transaction_timestamp", "statement_timestamp", "clock_timestamp", "timeofday",
    "current_database", "current_schemas", "current_setting", "getvariable",
    "current_query", "current_query_id", "current_connection_id", "current_transaction_id",
    "txid_current", "version",
}


def four_way_attribution(a: Decimal, b: Decimal, c: Decimal, d: Decimal) -> dict[str, str | bool]:
    data_effect, definition_effect = c - a, b - a
    interaction_effect, total_change = d - c - b + a, d - a
    return {"data_effect": str(data_effect), "definition_effect": str(definition_effect), "interaction_effect": str(interaction_effect), "data_contribution": str((data_effect + d - b) / 2), "definition_contribution": str((definition_effect + d - c) / 2), "total_change": str(total_change), "reconciles": data_effect + definition_effect + interaction_effect == total_change}


def _reject_volatile_expressions(query) -> None:
    """Reject known sources of variation, without assuming arbitrary SQL is deterministic."""
    from sqlglot import exp

    for node in query.find_all(exp.Func, exp.Column, exp.TableSample):
        if isinstance(node, exp.Column):
            volatile = (
                not node.table and not node.this.quoted and node.name.lower() in _SESSION_KEYWORDS
            )
        elif isinstance(node, exp.TableSample):
            volatile = node.args.get("seed") is None
        elif isinstance(node, (exp.Date, exp.Time, exp.Timestamp)) or (
            isinstance(node, exp.Cast) and node.is_type(*exp.DataType.TEMPORAL_TYPES)
        ):
            value = node.this.unnest() if node.this is not None else None
            volatile = (
                value is not None and value.is_string
                and value.name.strip().lower() in {"now", "today", "yesterday", "tomorrow"}
            )
        else:
            # Built-ins have canonical names (random -> RAND), anonymous calls retain theirs.
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            volatile = name in _VOLATILE_FUNCTIONS or (name == "age" and len(node.expressions) == 1)
        if volatile:
            raise ValueError("Metric SQL may not use volatile or session-dependent expressions.")


def validate_metric_sql(
    sql: str, allowed_tables: set[str] | None = None, *, for_replay: bool = False
) -> str:
    """Validate read-only SQL. Local replay also rejects known volatile expressions."""
    import sqlglot
    from sqlglot import exp
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned or ";" in cleaned:
        raise ValueError("Exactly one read-only SQL statement is required.")
    statements = sqlglot.parse(cleaned, dialect="duckdb")
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        raise ValueError("Only SELECT or WITH queries are allowed.")
    if statements[0].find(exp.Into):
        raise ValueError("Only read-only SELECT queries are allowed.")
    blocked = {"read_csv", "read_csv_auto", "read_parquet", "read_json", "http_get", "load_extension", "install_extension", "attach", "glob", "env", "getenv", "pragma"}
    for func in statements[0].find_all(exp.Func):
        if func.sql_name().lower() in blocked or func.name.lower() in blocked:
            raise ValueError("Metric SQL may not access external files, URLs, extensions, or attachments.")
    tables = {table.name.lower() for table in statements[0].find_all(exp.Table)}
    allowed = {name.lower() for name in (allowed_tables or {"source_data"})}
    if tables - allowed:
        raise ValueError("Metric SQL references a table that was not explicitly authorized.")
    if for_replay:
        _reject_volatile_expressions(statements[0])
    return cleaned
