"""Local synthetic SQL/CSV tests; no production data or network."""
import hashlib
import sqlite3
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.services import monthly_document_review as review
from app.services.connection_service import ConnectionService
from app.models.database import get_sessionmaker
from app.models.connection import DBConnection
from app.models.user import User


CSV = b"period,budget\n2026-01,100\n2026-02,120\n2026-03,130\n"


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "actuals.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE monthly_sales (month TEXT, revenue REAL)")
        db.executemany("INSERT INTO monthly_sales VALUES (?,?)", [("2025-12",999), ("2026-01",90), ("2026-03",150), ("2026-04",999)])
        db.execute("CREATE VIEW monthly_view AS SELECT * FROM monthly_sales")
        db.execute("CREATE TABLE daily_sales (month DATE, revenue REAL)")
        db.execute("INSERT INTO daily_sales VALUES ('2026-03-15',100)")
    return f"sqlite+aiosqlite:///{path}"


def params():
    return dict(filename="budget.csv", connection_id=str(uuid4()), schema="main", table_name="monthly_sales", month_column="month",
                actual_column="revenue", csv_month_column="period", csv_target_column="budget", start="2026-01", end="2026-03", metric_name="Sales", unit="USD")


@pytest.mark.asyncio
async def test_real_sql_join_missing_month_and_source_receipt(database):
    result = await review.execute_monthly_review(database, CSV, **params())
    assert result["status"] == "ready"
    artifact = result["artifact"]
    assert artifact["kind"] == "monthly_business_review"
    rows = artifact["data"]["months"]
    assert rows[0]["actual_minus_target"] == -10
    assert rows[1]["actual"] is None and rows[1]["target"] == 120
    assert rows[2]["actual_minus_target"] == 20 and rows[2]["mom_change"] is None
    assert artifact["data"]["coverage"]["comparable_months"] == 2
    source = result["source_evidence"]
    assert source["target"]["sha256"] == hashlib.sha256(CSV).hexdigest()
    assert source["actual"]["table"] == "monthly_sales"
    assert source["actual"]["read_mode"] == "read_only_transaction"
    assert "sqlite" not in repr(source) and str(database) not in repr(source)


@pytest.mark.asyncio
async def test_no_overlap_is_explicit_and_no_fallback(database):
    result = await review.execute_monthly_review(database, b"period,budget\n2026-02,120\n", **params())
    assert result["status"] == "insufficient_overlap"
    assert result["artifact"]["data"]["coverage"]["comparable_months"] == 0
    assert all(row["actual_minus_target"] is None for row in result["artifact"]["data"]["months"])


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [{"table_name":"unrelated"}, {"table_name":"monthly_view"}, {"table_name":"daily_sales"}, {"actual_column":"missing"}, {"actual_column":"month"}, {"schema":"pg_catalog"}, {"table_name":"not an identifier"}])
async def test_bad_mapping_refused(database, changes):
    with pytest.raises(review.MonthlyReviewInputError):
        await review.execute_monthly_review(database, CSV, **(params() | changes))


@pytest.mark.asyncio
@pytest.mark.parametrize("content", [b"period,budget\n", b"period,period,budget\n2026-01,2026-01,100\n", b"period,budget\n2026-01,100\n2026-01,99\n", b"period,budget\n2026-01,xxx\n", b"period,budget\n2026-04,100\n", b"period,budget\n2026-01\n"])
async def test_bad_csv_never_queries_database(monkeypatch, content):
    async def prohibited(*args, **kwargs):
        pytest.fail("Invalid CSV must not query actuals")
    monkeypatch.setattr(review, "read_monthly_actuals", prohibited)
    with pytest.raises(review.MonthlyReviewInputError):
        await review.execute_monthly_review("unused", content, **params())


@pytest.mark.asyncio
async def test_endpoint_owner_mapping_and_real_local_query(client, monkeypatch, database):
    await client.get("/api/v1/connections")
    async with get_sessionmaker()() as db:
        user = (await db.execute(select(User))).scalar_one()
        conn = DBConnection(id=uuid4(), user_id=user.id, name="fixture", db_type="postgresql", host="fixture.invalid", port=5432, database_name="fixture", username="fixture", password_encrypted="unused", ssl_mode="require", is_active=True)
        db.add(conn)
        await db.commit()
        conn_id = str(conn.id)
    # Routing and owner lookup are real; only connection establishment is replaced
    # by the disposable local SQLite fixture, exercising the real query function.
    monkeypatch.setattr(ConnectionService, "build_connection_string", lambda *_: "postgresql+asyncpg://fixture.invalid/fixture")
    actual_reader = review.read_monthly_actuals
    seen = []
    async def synthetic_read(connection_string, **kwargs):
        seen.append(connection_string)
        return await actual_reader(database, **kwargs)
    monkeypatch.setattr(review, "read_monthly_actuals", synthetic_read)
    form = params()
    form.pop("filename")
    form["connection_id"] = conn_id
    form["start_month"] = form.pop("start")
    form["end_month"] = form.pop("end")
    endpoint = "/api/v1/documents/monthly-review"
    files = {"file":("budget.csv", CSV, "text/csv")}
    refused = await client.post(endpoint, data=form, files=files)
    assert refused.status_code == 422 and seen == []
    form["confirm_comparable"] = "true"
    denied = await client.post(endpoint, data=form, files=files, headers={"Authorization":"Bearer other-owner"})
    assert denied.status_code == 404 and seen == []
    accepted = await client.post(endpoint, data=form, files=files)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["artifact"]["data"]["coverage"]["comparable_months"] == 2 and len(seen) == 1
    assert "fixture.invalid" not in accepted.text
    async with get_sessionmaker()() as db:
        connection = await db.get(DBConnection, UUID(conn_id))
        connection.is_active = False
        await db.commit()
    disabled = await client.post(endpoint, data=form, files=files)
    assert disabled.status_code == 404 and len(seen) == 1
