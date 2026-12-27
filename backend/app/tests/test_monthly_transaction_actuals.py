"""Synthetic, no production connection or provider."""
import duckdb
import pytest
from sqlalchemy import DateTime, Numeric
from sqlalchemy.dialects import postgresql
from app.services.monthly_transaction_actuals import build_transaction_query,decode_transaction_groups,TransactionReviewInputError
from app.services import monthly_document_review as review

@pytest.fixture
def fixture_db():
    with duckdb.connect(":memory:",config={"enable_external_access":"false"}) as db:
        db.execute("CREATE SCHEMA public")
        db.execute("CREATE TABLE public.orders (ordered_at TIMESTAMPTZ,amount DECIMAL(24,6))")
        db.execute("INSERT INTO public.orders VALUES ('2025-12-31 19:59:59-04',999),('2025-12-31 20:00:00-04',10),('2026-01-01 00:00:00+00',10),('2026-01-31 20:00:00-04',20),('2026-02-28 23:59:59+00',NULL),('2026-03-31 19:59:59-04',30),('2026-03-31 20:00:00-04',999),(NULL,99)")
        yield db

def query(db,mode,cap=10000):
    sql=build_transaction_query(schema="public",table_name="orders",date_column="ordered_at",date_type=DateTime(timezone=True),measure_column="amount" if mode=="sum" else "",measure_type=Numeric(24,6),aggregation=mode,start="2026-01",end="2026-03",row_limit=cap)
    compiled=str(sql.compile(dialect=postgresql.dialect(),compile_kwargs={"literal_binds":True}))
    result=db.execute(compiled)
    return [dict(zip([col[0] for col in result.description],row)) for row in result.fetchall()],compiled

def test_real_sql_sum_count_utc_null_duplicate_and_overflow(fixture_db):
    groups,sql=query(fixture_db,"sum")
    rows,coverage,total=decode_transaction_groups(groups,aggregation="sum")
    assert total==5 and [row["actual"] for row in rows]==["20.000000",None,"30.000000"] and coverage[1]["actual_withheld"]
    assert "LIMIT 10001" in sql
    groups,sql=query(fixture_db,"count")
    rows,coverage,total=decode_transaction_groups(groups,aggregation="count")
    assert total==5 and [row["actual"] for row in rows]==[2,2,1] and coverage[1]["null_measure_rows"] is None and "amount" not in sql
    groups,_=query(fixture_db,"count",cap=2)
    with pytest.raises(TransactionReviewInputError,match="No partial result"):
        decode_transaction_groups(groups,aggregation="count",row_limit=2)

@pytest.mark.asyncio
async def test_actual_target_csv_integration(fixture_db,monkeypatch):
    async def local_groups(*args,**kwargs):
        groups,sql=query(fixture_db,kwargs["aggregation"])
        return groups,sql,"TIMESTAMP"
    monkeypatch.setattr(review,"fetch_transaction_groups",local_groups)
    result=await review.execute_monthly_review("fixture",b"month,target\n2026-01,15\n2026-02,20\n2026-03,32\n",filename="budget.csv",connection_id="fixture",schema="public",table_name="orders",month_column="ordered_at",actual_column="amount",csv_month_column="month",csv_target_column="target",start="2026-01",end="2026-03",metric_name="Revenue",unit="USD",aggregation="sum",calendar_timezone="UTC",confirm_transaction_rows=True)
    assert [row["actual_minus_target"] for row in result["artifact"]["data"]["months"]]==[5,None,-2]
    assert result["source_evidence"]["actual"]["source_rows"]==5

@pytest.mark.parametrize("change", [{"confirm_transaction_rows":False},{"calendar_timezone":"local"},{"aggregation":"count"},{"schema":"pg_catalog"},{"table_name":"not a table"}])
def test_invalid_grain_or_scope_refused(change):
    args=dict(schema="public",table_name="orders",month_column="ordered_at",actual_column="amount",aggregation="sum",calendar_timezone="UTC",confirm_transaction_rows=True,start="2026-01",end="2026-03")
    with pytest.raises(review.MonthlyReviewInputError):review.validate_actual_selection(**(args|change))
