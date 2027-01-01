"""SDK-only replay regressions using local, synthetic inputs."""

from decimal import Decimal

import pytest

from metrictrace_sdk.core import validate_metric_sql
from metrictrace_sdk.local_replay import (
    LocalReplayError,
    execute_local_scalar,
    execute_local_scalar_in_process,
    run_local_four_way,
    run_local_four_way_in_process,
)
from metrictrace_sdk.regression import check_sql_regression


@pytest.fixture
def amounts(tmp_path):
    path = tmp_path / "amounts.csv"
    path.write_text("amount\n2\n5\n", encoding="utf-8")
    return str(path)


@pytest.mark.parametrize(
    ("sql", "error"),
    [
        ("SELECT amount FROM source_data ORDER BY amount", "exactly one"),
        ("SELECT amount FROM source_data WHERE amount < 0", "exactly one"),
        ("SELECT MIN(amount), MAX(amount) FROM source_data", "exactly one"),
        ("SELECT SUM(amount) FROM source_data WHERE amount < 0", "non-null"),
        ("SELECT COUNT(*) > 0 FROM source_data", "numeric"),
        ("SELECT 'text'", "numeric"),
        ("SELECT '123.45'", "numeric"),
        ("SELECT 'NaN'::DOUBLE", "non-finite"),
        ("SELECT 'Infinity'::DOUBLE", "non-finite"),
        ("SELECT '-Infinity'::DOUBLE", "non-finite"),
    ],
)
def test_rejects_invalid_scalar(amounts, sql, error):
    with pytest.raises(LocalReplayError, match=error):
        execute_local_scalar_in_process(amounts, sql)


def test_spawned_replay_rejects_a_second_row_even_if_null(amounts):
    with pytest.raises(LocalReplayError, match="exactly one"):
        execute_local_scalar(amounts, "SELECT 1 UNION ALL SELECT NULL")


def test_bounded_numeric_aggregates(amounts):
    assert execute_local_scalar_in_process(
        amounts, "SELECT SUM(amount) FROM source_data WHERE amount <= $cap", parameters={"cap": 5}
    ) == Decimal("7")
    assert execute_local_scalar_in_process(
        amounts, "SELECT COUNT(*) FROM source_data WHERE amount > 5"
    ) == Decimal("0")
    assert execute_local_scalar_in_process(
        amounts, "SELECT AVG(amount) FROM source_data"
    ) == Decimal("3.5")
    assert execute_local_scalar_in_process(
        amounts, "SELECT SUM(amount::DECIMAL(12, 2)) FROM source_data"
    ) == Decimal("7.00")


@pytest.mark.parametrize(
    "expression",
    [
        "RaNdOm()", "rand()", "main.random()", "uuid()", "gen_random_uuid()", "uuidv4()",
        "uuidv7()", "setseed(0.5)", "nextval('seq')", "currval('seq')", "lastval()",
        "now()", "today()", "current_date", "current_date()", "CURRENT_TIME",
        "current_time()", "get_current_time()", "timeofday()",
        "current_timestamp", "current_timestamp()", "get_current_timestamp()",
        "localtime", "localtime()", "localtimestamp", "localtimestamp()",
        "current_localtime()", "current_localtimestamp()",
        "transaction_timestamp()", "statement_timestamp()", "clock_timestamp()",
        "age(DATE '2020-01-01')", "TIMESTAMP 'now'", "'today'::DATE",
        "TRY_CAST(('NOW') AS TIMESTAMPTZ)", "date('today')", "DATE 'yesterday'", "DATE 'tomorrow'",
        "current_user", "session_user", "user", "user()", "current_role", "current_catalog",
        "current_schema", "current_schema()", "current_schemas(true)", "current_database()",
        "current_setting('TimeZone')", "getvariable('discount')", "current_query()",
        "current_query_id()", "current_connection_id()", "current_transaction_id()",
        "txid_current()", "version()",
    ],
)
def test_replay_refuses_known_volatile_expressions_statically(expression):
    with pytest.raises(ValueError, match="volatile"):
        validate_metric_sql(f"SELECT COUNT({expression}) FROM source_data", for_replay=True)


@pytest.mark.parametrize(
    "predicate",
    [
        "DATE '2024-01-01' >= CURRENT_DATE - INTERVAL '7 days'",
        "TIMESTAMP '2024-01-01' < now()",
        "DATE '2024-01-01' < DATE 'today'",
        "random() > 0.5",
    ],
)
def test_only_replay_rejects_volatile_predicates(amounts, monkeypatch, predicate):
    sql = f"SELECT SUM(amount) FROM source_data WHERE {predicate}"
    assert validate_metric_sql(sql) == sql

    def unexpected_execution(*args, **kwargs):
        pytest.fail("Replay must reject the query before worker or DuckDB setup")

    monkeypatch.setattr("metrictrace_sdk.local_replay.mp.get_context", unexpected_execution)
    monkeypatch.setattr("duckdb.connect", unexpected_execution)
    with pytest.raises(LocalReplayError, match="volatile"):
        execute_local_scalar(amounts, sql, for_replay=True)
    with pytest.raises(LocalReplayError, match="volatile"):
        execute_local_scalar_in_process(amounts, sql, for_replay=True)
    for replay in (run_local_four_way, run_local_four_way_in_process):
        with pytest.raises(LocalReplayError, match="volatile"):
            replay(amounts, amounts, sql, sql)


def test_non_replay_scalars_and_regression_still_accept_relative_dates(amounts):
    sql = "SELECT SUM(amount) FROM source_data WHERE CURRENT_DATE IS NOT NULL"
    assert execute_local_scalar_in_process(amounts, sql) == Decimal("7")
    report = check_sql_regression(
        amounts, "SELECT SUM(amount) FROM source_data", sql, max_absolute_difference="0"
    )
    assert report["status"] == "PASS"
    assert report["baseline"]["value"] == report["candidate"]["value"] == "7"


@pytest.mark.parametrize("for_replay", [False, True])
def test_shared_guards_apply_in_both_modes(for_replay):
    with pytest.raises(ValueError, match="read-only"):
        validate_metric_sql("SELECT 1; SELECT 2", for_replay=for_replay)
    with pytest.raises(ValueError, match="explicitly authorized"):
        validate_metric_sql("SELECT COUNT(*) FROM other", for_replay=for_replay)
    with pytest.raises(ValueError, match="external files"):
        validate_metric_sql("SELECT * FROM read_csv_auto('amounts.csv')", for_replay=for_replay)


def test_replay_sampling_requires_an_explicit_seed():
    unseeded = "SELECT COUNT(*) FROM source_data USING SAMPLE 10%"
    assert validate_metric_sql(unseeded) == unseeded
    with pytest.raises(ValueError, match="volatile"):
        validate_metric_sql(unseeded, for_replay=True)
    sql = "SELECT COUNT(*) FROM source_data USING SAMPLE 1 ROWS (reservoir, 42)"
    assert validate_metric_sql(sql, for_replay=True) == sql


def test_static_checks_distinguish_identifiers_literals_and_explicit_dates():
    sql = """SELECT SUM(random) AS today, COUNT("localtimestamp"), MAX(source_data.user),
                    age(DATE '2024-02-01', DATE '2024-01-01')
             FROM source_data WHERE status <> 'now()' /* current_date */"""
    assert validate_metric_sql(sql, for_replay=True) == sql


_PAID = """SELECT SUM(CAST(CAST(amount_inr AS DECIMAL(12, 2)) * 100 AS BIGINT))
           FROM source_data WHERE status = 'paid'"""
_EXCLUDE_MARKETPLACE = _PAID + " AND channel <> 'marketplace'"
_DIRECT = _PAID + " AND channel = 'direct'"


def _orders(path, rows):
    body = "".join(f"{i},retail,{row}\n" for i, row in enumerate(rows, start=1))
    path.write_text("record_id,segment,channel,status,amount_inr\n" + body, encoding="utf-8")
    return str(path)


@pytest.mark.parametrize(
    ("old_rows", "new_rows", "new_sql", "cells", "effects", "contributions", "total"),
    [
        pytest.param(
            ["direct,paid,100", "partner,paid,20", "direct,pending,11"],
            ["direct,paid,140", "partner,paid,20", "direct,pending,11"],
            _EXCLUDE_MARKETPLACE, ("12000", "12000", "16000", "16000"),
            ("4000", "0", "0"), ("4000", "0"), "4000", id="MT01",
        ),
        pytest.param(
            ["direct,paid,80", "marketplace,paid,25", "partner,paid,5", "direct,refunded,30"],
            ["direct,paid,80", "marketplace,paid,25", "partner,paid,5", "direct,refunded,30"],
            _DIRECT, ("11000", "8000", "11000", "8000"),
            ("0", "-3000", "0"), ("0", "-3000"), "-3000", id="MT02",
        ),
        pytest.param(
            ["direct,paid,70", "marketplace,paid,30"],
            ["direct,paid,55", "marketplace,paid,60"],
            _EXCLUDE_MARKETPLACE, ("10000", "7000", "11500", "5500"),
            ("1500", "-3000", "-3000"), ("0", "-4500"), "-4500", id="MT03",
        ),
        pytest.param(
            ["direct,paid,80", "marketplace,paid,20"],
            ["direct,paid,100", "marketplace,paid,40"],
            _DIRECT, ("10000", "8000", "14000", "10000"),
            ("4000", "-2000", "-2000"), ("3000", "-3000"), "0", id="MT04",
        ),
        pytest.param(
            ["direct,paid,0.02", "marketplace,paid,0.01", "direct,pending,1"],
            ["direct,paid,0.03", "marketplace,paid,0.02", "direct,cancelled,1"],
            _EXCLUDE_MARKETPLACE, ("3", "2", "5", "3"),
            ("2", "-1", "-1"), ("1.5", "-1.5"), "0", id="MT05",
        ),
    ],
)
def test_four_way_paise(tmp_path, old_rows, new_rows, new_sql, cells, effects, contributions, total):
    old = _orders(tmp_path / "old.csv", old_rows)
    new = _orders(tmp_path / "new.csv", new_rows)
    replay = run_local_four_way_in_process(old, new, _PAID, new_sql)
    assert replay["cells"] == {
        "old_data_old_definition": cells[0],
        "old_data_new_definition": cells[1],
        "new_data_old_definition": cells[2],
        "new_data_new_definition": cells[3],
    }
    assert replay["attribution"] == {
        "data_effect": effects[0],
        "definition_effect": effects[1],
        "interaction_effect": effects[2],
        "data_contribution": contributions[0],
        "definition_contribution": contributions[1],
        "total_change": total,
        "reconciles": True,
    }
    assert sum(map(Decimal, contributions)) == Decimal(total)
    assert run_local_four_way_in_process(old, new, _PAID, new_sql) == replay
