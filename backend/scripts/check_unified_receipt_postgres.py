"""Real PostgreSQL API contention gate; fixed disposable CI service only."""
import asyncio
import os
import tempfile
from uuid import UUID

from sqlalchemy import select, text, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

FIXTURE = "postgresql+asyncpg://metric_ci:metric_ci@127.0.0.1:5432/metric_watch_ci"
SCHEMA = "metric_receipt_ci"


async def run_fixture(root):
    # Ignore ambient credentials. No model or external stores are used.
    os.environ.update(ENVIRONMENT="test", AUTH_BYPASS="true", DATABASE_URL=FIXTURE,
                      HISTORICAL_STORAGE_DIR=root, HISTORICAL_STORAGE_BACKEND="local")
    from httpx import AsyncClient, ASGITransport
    from app.config import get_settings
    from app.main import app
    from app.dependencies import get_db
    from app.models.database import Base
    from app.models.metrictrace import ReplayJob, DecisionReceipt

    get_settings.cache_clear()
    management = create_async_engine(FIXTURE, connect_args={"timeout": 5})
    engine = None
    schema_created = False
    try:
        async with management.begin() as conn:
            assert (await conn.execute(text("SELECT current_database()"))).scalar_one() == "metric_watch_ci"
            await conn.execute(text("CREATE SCHEMA metric_receipt_ci"))
        schema_created = True
        engine = create_async_engine(FIXTURE, connect_args={
            "timeout": 5,
            "server_settings": {"search_path": SCHEMA, "application_name": SCHEMA, "statement_timeout": "20000"},
        })
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async def fixture_db():
            async with sessions() as db:
                try:
                    yield db
                    await db.commit()
                except BaseException:
                    await db.rollback()
                    raise

        app.dependency_overrides[get_db] = fixture_db
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                demo = await client.post("/api/v1/metrictrace/demo")
                assert demo.status_code == 200, demo.text
                replay_id = UUID(demo.json()["replay_id"])
                base = f"/api/v1/metrictrace/replays/{replay_id}"

                # Hold the exact shared replay row while both requests enter separate
                # server-backed sessions. Verify real lock contention, not merely
                # two sequential requests scheduled with gather().
                async with sessions() as gate:
                    assert await gate.get(ReplayJob, replay_id, with_for_update=True)
                    direct = asyncio.create_task(client.post(base + "/decision-receipt"))
                    integrated = asyncio.create_task(client.post(base + "/investigate", json={"key_columns": ["order_id"]}))
                    try:
                        for _ in range(100):
                            async with management.begin() as probe:
                                count = (await probe.execute(text(
                                    "SELECT count(*) FROM pg_stat_activity "
                                    "WHERE application_name = 'metric_receipt_ci' "
                                    "AND wait_event_type = 'Lock' AND query ILIKE '%FOR UPDATE%'"
                                ))).scalar_one()
                            if count >= 2:
                                break
                            if direct.done() or integrated.done():
                                raise AssertionError("A request completed without waiting on receipt row contention")
                            await asyncio.sleep(0.05)
                        else:
                            raise AssertionError("Both API requests did not contend on the replay lock")
                    finally:
                        await gate.rollback()
                        results = await asyncio.wait_for(asyncio.gather(direct, integrated), timeout=25)
                receipt, investigation = results
                assert receipt.status_code == 201, receipt.text
                assert investigation.status_code == 200, investigation.text
                report = investigation.json()["report"]
                assert receipt.json()["id"] == report["receipt_id"]
                assert receipt.json()["integrity_sha256"] == report["receipt_integrity_sha256"]
                assert report["findings"][0]["value"] == "-600000"
                stages = {s["key"]: s for s in report["stages"]}
                assert stages["dataset_diff"]["status"] == "completed", stages
                assert stages["dataset_diff"]["output"]["summary"]["modified"] == 2
                async with sessions() as db:
                    count = (await db.execute(select(func.count()).select_from(DecisionReceipt).where(
                        DecisionReceipt.replay_job_id == replay_id
                    ))).scalar_one()
                    assert count == 1
                print("PostgreSQL: two concurrent API requests contended on replay lock, shared one receipt and completed exact evidence.")
        finally:
            app.dependency_overrides.pop(get_db, None)
    finally:
        if engine is not None:
            await engine.dispose()
        if schema_created:
            async with management.begin() as conn:
                await conn.execute(text("DROP SCHEMA metric_receipt_ci CASCADE"))
        await management.dispose()
        get_settings.cache_clear()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="metric-receipt-ci-") as root:
        asyncio.run(asyncio.wait_for(run_fixture(root), timeout=60))
