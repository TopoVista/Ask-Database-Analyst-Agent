"""Regression tests for independently reproduced replay certification defects."""
from decimal import Decimal
from hashlib import sha256
import json

import pytest

from metrictrace_sdk.core import four_way_attribution, validate_metric_sql
from metrictrace_sdk.local_replay import (
    LocalReplayError, LocalReplayLimits, execute_local_scalar_in_process, run_local_four_way_in_process,
)
from metrictrace_sdk.reporting import create_report, verify_report, reproduce_report, create_platform_decision_receipt, verify_platform_decision_receipt


@pytest.fixture
def data(tmp_path):
    p = tmp_path / "amounts.csv"
    p.write_text("amount,kind\n2100000,paid\n300000,paid\n", encoding="utf-8")
    return str(p)


def test_exactly_one_row_and_column(data):
    assert execute_local_scalar_in_process(data, "SELECT SUM(amount) FROM source_data") == Decimal("2400000")
    for query in ("SELECT amount FROM source_data ORDER BY amount", "SELECT amount,kind FROM source_data", "SELECT amount FROM source_data WHERE FALSE", "SELECT SUM(amount) FROM source_data WHERE FALSE"):
        with pytest.raises(LocalReplayError, match="exactly one non-null scalar"):
            execute_local_scalar_in_process(data, query)


@pytest.mark.parametrize("q", [
    "SELECT random()", "SELECT epoch(now())", "SELECT current_timestamp", "SELECT uuid()",
    "SELECT current_setting('TimeZone')", "SELECT any_value(amount) FROM source_data",
    "SELECT amount FROM source_data LIMIT 1",
    "SELECT COUNT(*) FROM main.source_data", "SELECT COUNT(*) FROM range(100)",
    "SELECT COUNT(*) FROM read_csv_auto('synthetic.csv')",
    "WITH x AS (SELECT amount FROM other.x) SELECT SUM(amount) FROM x",
    "WITH RECURSIVE x AS (SELECT 1 UNION ALL SELECT 1 FROM x) SELECT count(*) FROM x",
])
def test_unsafe_or_unbounded_definition_is_rejected(q):
    with pytest.raises(ValueError):
        validate_metric_sql(q, {"source_data"})


def test_valid_cte_and_nested_alias(data):
    q = "WITH paid AS (SELECT amount FROM source_data WHERE kind='paid'), calc AS (SELECT SUM(amount) AS total FROM paid) SELECT total FROM calc"
    assert execute_local_scalar_in_process(data, q) == Decimal("2400000")
    assert execute_local_scalar_in_process(data, "SELECT SUM(amount) FROM (SELECT * FROM source_data) q") == Decimal("2400000")
    assert execute_local_scalar_in_process(data, 'WITH "PAID" AS (SELECT * FROM source_data) SELECT COUNT(*) FROM paid') == 2


def test_decimal_policy_exact_and_permitted_approximation(tmp_path):
    p = tmp_path / "money.csv"
    p.write_text("amount,kind\n10000000000000000.01,paid\n0.01,paid\n,other\n", encoding="utf-8")
    sql = "SELECT SUM(amount) FROM source_data"
    with pytest.raises(LocalReplayError, match="approximate"):
        execute_local_scalar_in_process(str(p), sql)
    schema = LocalReplayLimits(csv_decimal_types={"source_data":{"amount":"DECIMAL(38,2)"}})
    assert execute_local_scalar_in_process(str(p), sql, schema) == Decimal("10000000000000000.02")
    p.write_text("amount,kind\n1.005,paid\n0.01,paid\n", encoding="utf-8")
    with pytest.raises(LocalReplayError, match="exact scale/precision"):
        execute_local_scalar_in_process(str(p), sql, schema)
    assert execute_local_scalar_in_process(str(p), sql, LocalReplayLimits(allow_approximate_csv=True)).is_finite()


def test_exact_high_precision_reconciliation():
    old = Decimal("10000000000000000000000000000.01")
    new = Decimal("10000000000000000000000000000.02")
    r = four_way_attribution(old, old, new, new)
    assert Decimal(r["total_change"]) == Decimal(".01")
    assert Decimal(r["data_contribution"]) == Decimal(".01")
    assert Decimal(r["definition_contribution"]) == 0
    assert Decimal(r["interaction_effect"]) == 0
    assert r["reconciles"]
    with pytest.raises(ValueError): four_way_attribution(Decimal("NaN"), old, new, new)


def test_rehashed_receipt_math_still_fails(data):
    sql = "SELECT SUM(amount) FROM source_data"
    replay = run_local_four_way_in_process(data,data,sql,sql)
    report = create_report(data,data,sql,sql,replay,LocalReplayLimits())
    assert verify_report(report)["valid"]
    report = json.loads(json.dumps(report))
    report["replay"]["cells"]["new_data_new_definition"] = "12"
    report.pop("integrity_sha256")
    report["integrity_sha256"] = sha256(json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    verdict = verify_report(report)
    assert verdict["integrity_valid"] and not verdict["valid"] and not verdict["reconciliation_valid"]
    assert reproduce_report(report,data,data,sql,sql)["reexecution"]["status"] == "INVALID_RECEIPT"
    cells = {k: {"result":v} for k,v in replay["cells"].items()}
    platform = create_platform_decision_receipt({"schema_version":"1.0","replay_id":"synthetic","cells":cells,"attribution":replay["attribution"]})
    assert verify_platform_decision_receipt(platform)["valid"]
    platform["cells"]["new_data_new_definition"]["result"] = "13"
    platform.pop("integrity_sha256")
    platform["integrity_sha256"] = sha256(json.dumps(platform,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    assert not verify_platform_decision_receipt(platform)["valid"]


def test_decimal_policy_is_bound_to_report(tmp_path):
    p = tmp_path / "money.csv"
    p.write_text("amount,kind\n1.01,paid\n0.02,paid\n", encoding="utf-8")
    schema = LocalReplayLimits(csv_decimal_types={"source_data":{"amount":"DECIMAL(38,2)"}})
    sql = "SELECT SUM(amount) FROM source_data"
    replay = run_local_four_way_in_process(str(p),str(p),sql,sql,schema)
    report = create_report(str(p),str(p),sql,sql,replay,schema)
    assert report["inputs"]["csv_numeric_policy"]["decimal_types"]["source_data"]["amount"] == "DECIMAL(38,2)"
    mismatch = reproduce_report(report,str(p),str(p),sql,sql)
    assert mismatch["reexecution"]["status"] == "INPUT_MISMATCH"
    assert mismatch["reexecution"]["mismatches"][0]["kind"] == "csv_numeric_policy_mismatch"


def test_local_report_refuses_files_changed_after_replay(tmp_path):
    p = tmp_path / "data.csv"
    p.write_text("amount\n10\n")
    sql = "SELECT SUM(amount) FROM source_data"
    replay = run_local_four_way_in_process(str(p), str(p), sql, sql)
    assert replay["pinned_input_evidence"]["old_datasets"]["source_data"]["sha256"] == sha256(p.read_bytes()).hexdigest()
    p.write_text("amount\n11\n")
    with pytest.raises(ValueError, match="source identities differ"):
        create_report(str(p), str(p), sql, sql, replay, LocalReplayLimits())


def test_snapshot_size_budget_fails_closed(data):
    with pytest.raises(LocalReplayError, match="snapshot copy limit"):
        run_local_four_way_in_process(data, data, "SELECT SUM(amount) FROM source_data", "SELECT SUM(amount) FROM source_data", LocalReplayLimits(max_snapshot_bytes=1))

@pytest.mark.parametrize("q", [
    "SELECT '42'", "SELECT true", "SELECT current_localtimestamp()", "SELECT localtimestamp",
    "SELECT COUNT(*) FROM source_data USING SAMPLE 10%",
    "SELECT COUNT(*) FROM source_data TABLESAMPLE BERNOULLI(10%)",
    "SELECT CAST(9007199254740993 AS DOUBLE)", "SELECT 3/2",
    "SELECT CAST(CAST(9007199254740993 AS DOUBLE) AS BIGINT)",
    "SELECT CAST(3/2 AS BIGINT)", "SELECT CAST(9e16 AS BIGINT)",
])
def test_r3_holdouts_rejected(data, q):
    with pytest.raises(LocalReplayError):
        execute_local_scalar_in_process(data, q)


def test_r3_approximation_is_explicit_and_reported(data):
    limits = LocalReplayLimits(allow_approximate_csv=True)
    assert execute_local_scalar_in_process(data, "SELECT 3/2", limits) == Decimal("1.5")
    replay = run_local_four_way_in_process(data,data,"SELECT 3/2","SELECT 3/2",limits)
    assert replay["numeric_mode"] == "approximate_permitted"
    report = create_report(data,data,"SELECT 3/2","SELECT 3/2",replay,limits)
    assert verify_report(report)["valid"]


@pytest.mark.parametrize("case", ["pin", "schema_version", "contradiction", "schemas_null", "compatibility", "numeric_mode"])
def test_r3_rehashed_malformed_receipts_fail(data, case):
    from metrictrace_sdk.reporting import generate_investigation_report
    sql="SELECT SUM(amount) FROM source_data"
    report=create_report(data,data,sql,sql,run_local_four_way_in_process(data,data,sql,sql),LocalReplayLimits())
    assert verify_report(report)["valid"]
    if case=="pin": report["replay"].pop("pinned_input_evidence")
    if case=="schema_version": report["report_schema_version"]="999"
    if case=="contradiction": report["decision_receipt"]["evidence"]["old_sql_sha256"]="c"*64
    if case=="schemas_null": report["schemas"]=None
    if case=="compatibility": report["schemas"]["compatibility"]["compatible"]=False
    if case=="numeric_mode": report["replay"]["numeric_mode"]="approximate_permitted"
    report.pop("integrity_sha256")
    report["integrity_sha256"]=sha256(json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    assert not verify_report(report)["valid"]
    with pytest.raises(ValueError, match="structurally complete"):
        generate_investigation_report(report)


def test_r3_context_isolation():
    from decimal import Context, localcontext
    with localcontext(Context(prec=3,Emax=5,Emin=-5)):
        r=four_way_attribution(Decimal("1000000000"),Decimal("1000000000"),Decimal("1000000001"),Decimal("1000000001"))
        assert r["total_change"]=="1"

@pytest.mark.parametrize("sql", [
    "SELECT amount FROM source_data OFFSET 1",
    "SELECT amount FROM source_data ORDER BY kind LIMIT 1",
    "SELECT DISTINCT ON (kind) amount FROM source_data",
    "SELECT SUM(amount) FROM (SELECT DISTINCT ON (kind) amount FROM source_data) t",
    "SELECT SUM(amount) OVER (ORDER BY kind ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) FROM source_data",
])
def test_r4_order_dependent_selection_refused(data, sql):
    with pytest.raises(LocalReplayError):
        execute_local_scalar_in_process(data, sql)


@pytest.mark.parametrize("case", ["compiler_missing","compiler_fake","platform_versions","contract_fake","engine_missing","engine_null","negative_duration","negative_timeout","negative_cap","threads_zero","bad_timestamp", "executed_definition_missing"])
def test_r4_report_metadata_refused(data, case):
    sql="SELECT SUM(amount) FROM source_data"
    report=create_report(data,data,sql,sql,run_local_four_way_in_process(data,data,sql,sql),LocalReplayLimits())
    assert verify_report(report)["valid"]
    r=report["decision_receipt"]; ex=report["execution"]
    if case=="compiler_missing": r.pop("compiler")
    if case=="compiler_fake": r["compiler"]={"name":"fake","version":"99","dialect":"sqlite"}
    if case=="platform_versions": r["dataset_version_identifiers"]={"old":"fake"}
    if case=="contract_fake": r["contract_outcomes"]=[]
    if case=="engine_missing": report.pop("duckdb_version")
    if case=="engine_null": r["execution_engine"]=None
    if case=="negative_duration": ex["duration_ms"]=-1
    if case=="negative_timeout": ex["limits"]["timeout_seconds"]=-1
    if case=="negative_cap": ex["limits"]["max_snapshot_bytes"]=-1
    if case=="threads_zero": ex["limits"]["threads"]=0
    if case=="bad_timestamp": report["created_at_utc"]="not-a-date"
    if case=="executed_definition_missing": report["replay"].pop("definition_binding")
    report.pop("integrity_sha256")
    report["integrity_sha256"]=sha256(json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    assert not verify_report(report)["valid"]


def test_r4_report_rejects_definition_substitution(data):
    sql="SELECT SUM(amount) FROM source_data"
    replay=run_local_four_way_in_process(data,data,sql,sql)
    with pytest.raises(ValueError,match="supplied definitions"):
        create_report(data,data,"SELECT COUNT(*) FROM source_data",sql,replay,LocalReplayLimits())


def test_r4_exact_mixed_format_history(tmp_path):
    import duckdb
    old = tmp_path/"old.csv"; new=tmp_path/"new.parquet"
    old.write_text("amount,status\n10000000000000000.01,paid\n0.01,paid\n")
    with duckdb.connect() as c:
        c.execute(f"COPY (SELECT 10000000000000000.03::DECIMAL(38,2) AS amount, 'paid' status) TO '{new}' (FORMAT PARQUET)")
    limits=LocalReplayLimits(csv_decimal_types={"source_data":{"amount":"DECIMAL(38,2)"}})
    sql="SELECT SUM(amount) FROM source_data"
    replay=run_local_four_way_in_process(str(old),str(new),sql,sql,limits)
    assert replay["attribution"]["total_change"]=="0.01"
    assert verify_report(create_report(str(old),str(new),sql,sql,replay,limits))["valid"]
    with pytest.raises(LocalReplayError,match="must match native Parquet"):
        execute_local_scalar_in_process(str(new),sql,LocalReplayLimits(csv_decimal_types={"source_data":{"amount":"DECIMAL(20,3)"}}))


@pytest.mark.parametrize("sql",[
    "SELECT SUM(a.amount) FROM source_data a ASOF JOIN source_data b ON a.amount>=b.amount",
    "SELECT SUM(a.amount) FROM source_data a POSITIONAL JOIN source_data b",
])
def test_r6_order_sensitive_join_refused(data,sql):
    with pytest.raises(LocalReplayError,match="Order-dependent"):
        execute_local_scalar_in_process(data,sql)


def test_r6_report_enforces_executed_precision_policy(tmp_path):
    p=tmp_path/"amount.csv";p.write_text("amount\n1.01\n")
    sql="SELECT SUM(amount) FROM source_data"
    a=LocalReplayLimits(csv_decimal_types={"source_data":{"amount":"DECIMAL(38,2)"}})
    b=LocalReplayLimits(csv_decimal_types={"source_data":{"amount":"DECIMAL(38,3)"}})
    replay=run_local_four_way_in_process(str(p),str(p),sql,sql,a)
    with pytest.raises(ValueError,match="numeric policy differ"):
        create_report(str(p),str(p),sql,sql,replay,b)


@pytest.mark.parametrize("case",["duplicates","format","float_param","cap"])
def test_r6_consistent_rehash_rejects_bad_metadata(data,case):
    sql="SELECT SUM(amount) FROM source_data"
    report=create_report(data,data,sql,sql,run_local_four_way_in_process(data,data,sql,sql),LocalReplayLimits())
    assert verify_report(report)["valid"]
    if case=="duplicates":
        report["schemas"]["old"]["source_data"]["columns"].append(report["schemas"]["old"]["source_data"]["columns"][0])
    if case=="format":
        report["schemas"]["old"]["source_data"]["format"]="parquet"
    if case=="float_param":
        for obj in (report["inputs"],report["replay"]["definition_binding"],report["decision_receipt"]["evidence"]):
            obj["parameters"]={"x":1.25}
    if case=="cap":
        for obj in (report["execution"]["limits"],report["replay"]["execution_limits"]):
            obj["max_input_bytes"]=obj["max_snapshot_bytes"]=1
    report.pop("integrity_sha256")
    report["integrity_sha256"]=sha256(json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    assert not verify_report(report)["valid"]


def test_r7_bool_parameter_is_not_integer(data):
    sql="SELECT CASE WHEN CAST($x AS VARCHAR)='true' THEN 11 ELSE 22 END"
    limits=LocalReplayLimits()
    replay=run_local_four_way_in_process(data,data,sql,sql,limits,parameters={"x":True})
    assert replay["cells"]["old_data_old_definition"]=="11"
    assert execute_local_scalar_in_process(data,sql,limits,parameters={"x":1})==22
    with pytest.raises(ValueError,match="definitions or parameters differ"):
        create_report(data,data,sql,sql,replay,limits,parameters={"x":1})
    report=create_report(data,data,sql,sql,replay,limits,parameters={"x":True})
    assert verify_report(report)["valid"]
    verdict=reproduce_report(report,data,data,sql,sql,limits=limits,parameters={"x":1})
    assert verdict["reexecution"]["status"]=="INPUT_MISMATCH"
    report["inputs"]["parameters"]={"x":1}
    report.pop("integrity_sha256")
    report["integrity_sha256"]=sha256(json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    assert not verify_report(report)["valid"]


@pytest.mark.parametrize("case",["result_cap","double_exact","missing_decimal_column","bool_limit"])
def test_r7_coherent_rehash_contradictions(data,case):
    sql="SELECT SUM(amount) FROM source_data"
    report=create_report(data,data,sql,sql,run_local_four_way_in_process(data,data,sql,sql),LocalReplayLimits())
    assert verify_report(report)["valid"]
    if case=="result_cap":
        for obj in (report["execution"]["limits"],report["replay"]["execution_limits"]):
            obj["max_result_bytes"]=1
    if case=="double_exact":
        for side in ("old","new"):
            report["schemas"][side]["source_data"]["columns"][0]["type"]="DOUBLE"
    if case=="missing_decimal_column":
        declared={"source_data":{"nonexistent":"DECIMAL(38,2)"}}
        for obj in (report["inputs"]["csv_numeric_policy"],report["decision_receipt"]["evidence"]["csv_numeric_policy"]):
            obj["decimal_types"]=declared
        for obj in (report["execution"]["limits"],report["replay"]["execution_limits"]):
            obj["csv_decimal_types"]=declared
    if case=="bool_limit":
        report["replay"]["execution_limits"]=dict(report["execution"]["limits"],threads=True)
    report.pop("integrity_sha256")
    report["integrity_sha256"]=sha256(json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    assert not verify_report(report)["valid"]


@pytest.mark.parametrize("threads",[0,33,True,1.5])
def test_r7_refuse_invalid_threads_before_execution(data,threads):
    with pytest.raises(LocalReplayError, match="Thread limit"):
        execute_local_scalar_in_process(data,"SELECT SUM(amount) FROM source_data",LocalReplayLimits(threads=threads))


@pytest.mark.parametrize("value",[2**64,2**128+1,-2**127-1])
def test_r8_outside_native_parameter_binding_refused(data,value):
    sql="SELECT CASE WHEN CAST($x AS VARCHAR)='0' THEN 11 ELSE 22 END"
    with pytest.raises(LocalReplayError,match="outside the native DuckDB binding range"):
        execute_local_scalar_in_process(data,sql,parameters={"x":value})


@pytest.mark.parametrize("value",[-2**127,-2**63-1,-2**63,2**63,2**64-1])
def test_r8_native_parameter_boundaries_exact(data,value):
    sql="SELECT CASE WHEN CAST($x AS VARCHAR)=$expected THEN 11 ELSE 22 END"
    assert execute_local_scalar_in_process(data,sql,parameters={"x":value,"expected":str(value)})==11


@pytest.mark.parametrize("sql",[
    "SELECT CAST(170141183460469231731687303715884105728 % 3 AS BIGINT)",
    "SELECT CAST(340282366920938463463374607431768211457 % 3 AS BIGINT)",
    "SELECT CASE WHEN CAST(1.000000000000000000000000000000000000001 AS VARCHAR)='1.0' THEN 11 ELSE 22 END",
    "SELECT CAST(0.000000000000000000000000000000000000001 AS BIGINT)",
    "SELECT -170141183460469231731687303715884105729",
])
def test_r8_native_literal_overflow_refused(data,sql):
    with pytest.raises(LocalReplayError,match="outside the native"):
        execute_local_scalar_in_process(data,sql)


def test_r8_native_literals_preserve_boundaries(data):
    for number in (2**127-1,-2**127):
        assert execute_local_scalar_in_process(data,f"SELECT {number}")==Decimal(number)
    assert execute_local_scalar_in_process(data,"SELECT 0.1234567890123456789012345678901234567")==Decimal("0.1234567890123456789012345678901234567")


@pytest.mark.parametrize("sql", [
    "SELECT CAST(9007199254740993.01 // 3 AS DECIMAL(38,2))",
    "SELECT 9007199254740993.01 // 3",
    "SELECT 7 // 2",
    "SELECT -7 // 2",
    "SELECT 7 // -2",
    "SELECT CAST(7 // 2 AS BIGINT)",
])
def test_r9_integer_division_refuses_unproven_exact_math(data,sql):
    with pytest.raises(LocalReplayError,match="approximate SQL arithmetic"):
        execute_local_scalar_in_process(data,sql)


def test_r9_integer_division_requires_explicit_approximate_policy(data):
    limits=LocalReplayLimits(allow_approximate_csv=True)
    assert execute_local_scalar_in_process(data,"SELECT 7 // 2",limits)==3
    assert execute_local_scalar_in_process(data,"SELECT -7 // 2",limits)==-3
    replay=run_local_four_way_in_process(data,data,"SELECT 7 // 2","SELECT -7 // 2",limits)
    assert replay["numeric_mode"]=="approximate_permitted"


@pytest.mark.parametrize("sql",[
    "SELECT CAST(CAST(9007199254740993 AS UHUGEINT)+CAST(0 AS HUGEINT) AS BIGINT)",
    "SELECT CAST(FLOOR(9007199254740993::BIGINT) AS BIGINT)",
    "SELECT CAST(CEIL(9007199254740993::BIGINT) AS BIGINT)",
    "SELECT CAST(ROUND(9007199254740993::BIGINT) AS BIGINT)",
    "SELECT CAST(EXTRACT(EPOCH FROM TIMESTAMP '1970-01-01 00:00:00.01') AS DECIMAL(38,2))",
])
def test_r10_implicit_double_overloads_refused(data,sql):
    with pytest.raises(LocalReplayError,match="potentially approximate"):
        execute_local_scalar_in_process(data,sql)


def test_r10_uhugeint_source_exact_refused(tmp_path):
    import duckdb
    p=tmp_path/"unsigned.parquet"
    with duckdb.connect() as c:
        c.execute(f"COPY (SELECT CAST(9007199254740993 AS UHUGEINT) AS amount) TO '{p}' (FORMAT PARQUET)")
    with pytest.raises(LocalReplayError,match="potentially approximate numeric source"):
        execute_local_scalar_in_process(str(p),"SELECT COUNT(*) FROM source_data")


def test_r10_financial_sum_count_join_supported(tmp_path):
    amount=tmp_path/"orders.csv"; amount.write_text("amount,id\n9007199254740993.01,1\n0.01,2\n")
    customer=tmp_path/"customers.csv"; customer.write_text("id,paid\n1,true\n2,true\n")
    limits=LocalReplayLimits(csv_decimal_types={"orders":{"amount":"DECIMAL(38,2)"}})
    sources={"orders":str(amount),"customers":str(customer)}
    assert execute_local_scalar_in_process(sources,"SELECT SUM(amount) FROM orders JOIN customers USING (id) WHERE paid",limits)==Decimal("9007199254740993.02")
    assert execute_local_scalar_in_process(sources,"SELECT COUNT(*) FROM orders JOIN customers USING (id) WHERE paid",limits)==2


def test_r10_rounding_opt_in(data):
    allowed=LocalReplayLimits(allow_approximate_csv=True)
    assert execute_local_scalar_in_process(data,"SELECT FLOOR(7)",allowed)==7
    assert execute_local_scalar_in_process(data,"SELECT EXTRACT(EPOCH FROM TIMESTAMP '1970-01-01 00:00:01')",allowed)==1
