"""Dependency-light deterministic computation shared by Lite and Platform."""
from __future__ import annotations

from decimal import Context, Decimal, localcontext


def four_way_attribution(a: Decimal, b: Decimal, c: Decimal, d: Decimal) -> dict[str, str | bool]:
    values = (a, b, c, d)
    if not all(isinstance(value, Decimal) and value.is_finite() for value in values):
        raise ValueError("Attribution requires four finite Decimal values.")
    # Retain every significant decimal position across the operands, plus three
    # carry/half-cent positions for four terms and division by two. Bound the
    # range to prevent huge user-supplied exponents from allocating large numbers.
    precision = max(value.adjusted() for value in values) - min(
        value.as_tuple().exponent for value in values
    ) + 4
    if precision > 4096 or any(abs(value.adjusted()) > 4096 or abs(value.as_tuple().exponent) > 4096 for value in values):
        raise ValueError("Metric precision exceeds the supported exact attribution range.")
    with localcontext(Context(prec=max(28, precision), Emax=999999, Emin=-999999)) as context:
        data_effect, definition_effect = c - a, b - a
        interaction_effect, total_change = d - c - b + a, d - a
        data_contribution = (data_effect + d - b) / 2
        definition_contribution = (definition_effect + d - c) / 2
        reconciles = (
            data_effect + definition_effect + interaction_effect == total_change
            and data_contribution + definition_contribution == total_change
        )
        if not reconciles:
            raise ValueError("Exact metric attribution failed reconciliation.")
        return {
            "data_effect": str(data_effect), "definition_effect": str(definition_effect),
            "interaction_effect": str(interaction_effect),
            "data_contribution": str(data_contribution),
            "definition_contribution": str(definition_contribution),
            "total_change": str(total_change), "reconciles": True,
        }


def validate_metric_sql(sql: str, allowed_tables: set[str] | None = None) -> str:
    import sqlglot
    from sqlglot import exp
    from sqlglot.optimizer.scope import Scope, traverse_scope
    from sqlglot.optimizer.normalize_identifiers import normalize_identifiers

    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned or ";" in cleaned:
        raise ValueError("Exactly one read-only SQL statement is required.")
    statements = sqlglot.parse(cleaned, dialect="duckdb")
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        raise ValueError("Only SELECT or WITH queries are allowed.")
    statement = statements[0]
    if statement.find(exp.Into):
        raise ValueError("Only read-only SELECT queries are allowed.")
    blocked = {
        "read_csv", "read_csv_auto", "read_parquet", "read_json", "read_json_auto",
        "http_get", "load_extension", "install_extension", "attach", "glob", "env",
        "getenv", "pragma", "read_blob", "read_text", "query", "query_table",
    }
    volatile = {
        "random", "rand", "now", "today", "current_date", "current_time",
        "current_timestamp", "current_datetime", "localtime", "localtimestamp",
        "transaction_timestamp", "statement_timestamp", "clock_timestamp",
        "get_current_timestamp", "current_localtimestamp", "current_localtime", "uuid", "uuidv4", "uuidv7", "gen_random_uuid",
        "nextval", "currval", "setseed", "txid_current", "current_setting",
        "getvariable", "current_database", "current_schema", "current_user",
        "session_user", "current_role", "version", "current_query",
    }
    # An unordered first/last/any-value selection is not stable under reordered
    # rows or worker scheduling. Require explicit deterministic alternatives.
    order_dependent = {"first", "last", "any_value", "arbitrary", "arg_max", "arg_min", "argmax", "argmin"}
    for func in statement.find_all(exp.Func):
        names = {func.sql_name().lower(), func.name.lower()}
        if names & blocked:
            raise ValueError("Metric SQL may not access external files, URLs, extensions, or attachments.")
        if names & volatile:
            raise ValueError("Metric SQL may not depend on volatile time, random, session, or sequence values.")
        if names & order_dependent:
            raise ValueError("Metric SQL may not use order-dependent scalar selection; specify a deterministic aggregate.")
    if statement.find(exp.TableSample):
        raise ValueError("Metric SQL may not use sampling; deterministic historical replay requires complete inputs.")
    for node in statement.find_all(exp.Column):
        if not node.table and node.name.lower() in volatile and not node.this.args.get("quoted"):
            raise ValueError("Metric SQL may not depend on volatile time or session values.")
    for node in statement.find_all(exp.With):
        if node.args.get("recursive"):
            raise ValueError("Recursive CTEs are not supported by bounded metric replay.")
    if any(str(node.args.get("method", "")).upper() in {"ASOF","POSITIONAL"} for node in statement.find_all(exp.Join)):
        raise ValueError("Order-dependent ASOF and POSITIONAL joins are not supported.")
    if statement.find(exp.Window) or any(node.args.get("on") for node in statement.find_all(exp.Distinct)):
        raise ValueError("Order-dependent window and DISTINCT ON selection are not supported.")
    for node in statement.find_all(exp.Query):
        if node.args.get("limit") or node.args.get("offset"):
            constant_projection = isinstance(node, exp.Select) and all(
                isinstance(item.this if isinstance(item, exp.Alias) else item, exp.Literal)
                for item in node.selects
            )
            if not constant_projection:
                raise ValueError("Metric SQL nonliteral LIMIT/OFFSET is not supported; ORDER BY alone does not prove a unique tie-breaker.")
    allowed = {name.lower() for name in ({"source_data"} if allowed_tables is None else allowed_tables)}
    # Resolve CTEs/subqueries in their actual scope. A globally collected CTE
    # alias could incorrectly whitelist unrelated schema-qualified base tables.
    scoped_statement = normalize_identifiers(statement.copy(), dialect="duckdb")
    seen = set()
    try:
        for scope in traverse_scope(scoped_statement):
            for _, (node, source) in scope.selected_sources.items():
                if isinstance(node, exp.Table):
                    if node.db or node.catalog:
                        raise ValueError("Metric SQL references a non-authorized qualified table.")
                    seen.add(id(node))
                if isinstance(source, Scope):
                    continue
                if not isinstance(source, exp.Table):
                    continue
                seen.add(id(source))
                # Only logical, unqualified identifier tables are admitted.
                if not isinstance(source.this, exp.Identifier) or source.db or source.catalog:
                    raise ValueError("Metric SQL references a non-authorized table or table function.")
                if source.name.lower() not in allowed:
                    raise ValueError("Metric SQL references a table that was not explicitly authorized.")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Metric SQL dependencies could not be resolved safely.") from exc
    # Fail closed on any table syntax which the scope traversal didn't resolve.
    if any(id(table) not in seen for table in scoped_statement.find_all(exp.Table)):
        raise ValueError("Metric SQL contains unresolved table references.")
    return cleaned


def validate_local_numeric_capabilities(sql: str, allow_approximate: bool) -> None:
    """A deliberately bounded input-language contract, not a generic SQL sandbox."""
    import sqlglot
    from sqlglot import exp
    statement = sqlglot.parse_one(sql, dialect="duckdb")
    exact_functions = {
        "sum", "count", "min", "max", "abs", "coalesce", "nullif", "if",
        "case", "cast", "try_cast", "greatest", "least", "lower", "upper",
        "trim", "length", "substring", "date", "date_trunc",
        "year", "month", "day", "exists",
    }
    approximate_functions = {"avg", "mean", "sqrt", "ln", "log", "log2", "log10", "exp", "power", "pow", "floor", "ceil", "round", "extract"}
    for func in statement.find_all(exp.Func):
        name = func.name.lower() if isinstance(func, exp.Anonymous) else func.sql_name().lower()
        if name in approximate_functions and not allow_approximate:
            raise ValueError("Exact replay rejects potentially approximate SQL function " + name + "; use explicit approximate mode or a supported native exact expression.")
        if name not in exact_functions and not (allow_approximate and name in approximate_functions):
            raise ValueError("Metric SQL function is outside the supported bounded numeric capabilities: " + name)
    if allow_approximate:
        return
    if statement.find(exp.Div) or statement.find(exp.IntDiv) or statement.find(exp.Pow):
        raise ValueError("Exact replay rejects approximate SQL arithmetic; use explicit approximate mode.")
    for dtype in statement.find_all(exp.DataType):
        if dtype.this in {exp.DataType.Type.FLOAT, exp.DataType.Type.DOUBLE, exp.DataType.Type.UINT128}:
            raise ValueError("Exact replay rejects potentially approximate or non-finite SQL casts, including mixed-sign UHUGEINT promotion; use explicit approximate mode.")
    import re
    for literal in statement.find_all(exp.Literal):
        if literal.is_string:
            continue
        token = literal.this
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]*)?", token):
            raise ValueError("Exact replay rejects unsupported numeric literal syntax, including exponent-form literals.")
        if "." in token:
            # DuckDB interprets >38 lexical decimal digits as DOUBLE;
            # preserve only its supported native fixed-point literal range.
            if len(token.replace(".","")) > 38:
                raise ValueError("Exact replay rejects decimal literals outside the native 38-digit range.")
        else:
            digits = token.lstrip("0") or "0"
            parent=literal.parent
            while isinstance(parent, exp.Paren):
                parent=parent.parent
            negative=isinstance(parent, exp.Neg)
            # Bound before converting, avoiding arbitrary-sized Python int.
            if len(digits)>39 or int(digits)>2**127-(0 if negative else 1):
                raise ValueError("Exact replay rejects integer literals outside the native signed HUGEINT range.")
