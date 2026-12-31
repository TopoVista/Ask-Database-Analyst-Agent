"""Pure authoring template verification; no database or query execution."""
from dataclasses import replace

import pytest

from app.services.authored_definition_template import Scope, Template, render_template

SCOPE = Scope("public", "orders", "one row per order", "2026-12-01", "2026-12-31")
SCHEMA = {"tables": [{"schema": "public", "table": "orders", "columns": [
    {"column_name": "amount", "data_type": "numeric"},
    {"column_name": "status", "data_type": "text"},
    {"column_name": "ratio", "data_type": "double precision"},
]}]}


def test_templates():
    assert render_template(SCOPE, Template("count"), SCHEMA, "count", None) == 'SELECT COUNT(*) FROM "orders"'
    sql = render_template(SCOPE, Template("sum", "amount", "status", "paid"), SCHEMA, "INR", "INR")
    assert sql == '''SELECT SUM("amount") FROM "orders" WHERE "status" = 'paid' '''.strip()
    assert "''" in render_template(SCOPE, Template("sum", "amount", "status", "a'b"), SCHEMA, "INR", "INR")


@pytest.mark.parametrize("scope,template,schema,unit,currency", [
    (SCOPE, Template("sum", "ratio"), SCHEMA, "INR", "INR"),
    (SCOPE, Template("sum", "missing"), SCHEMA, "INR", "INR"),
    (SCOPE, Template("sum", "amount", "amount", "paid"), SCHEMA, "INR", "INR"),
    (SCOPE, Template("sum", "amount"), SCHEMA, "USD", "INR"),
    (SCOPE, Template("count"), SCHEMA, "count", "INR"),
    (replace(SCOPE, report_end="2026-11-01"), Template("count"), SCHEMA, "count", None),
    (replace(SCOPE, table="missing"), Template("count"), SCHEMA, "count", None),
    (SCOPE, Template("count"), {"tables": SCHEMA["tables"] * 2}, "count", None),
    (SCOPE, Template("count"), {"tables": []}, "count", None),
    (SCOPE, Template("count"), {"amount": "int64"}, "count", None),
    (SCOPE, Template("sum", "amount", "status", ""), SCHEMA, "INR", "INR"),
])
def test_reject_unsupported(scope, template, schema, unit, currency):
    with pytest.raises(ValueError):
        render_template(scope, template, schema, unit, currency)
