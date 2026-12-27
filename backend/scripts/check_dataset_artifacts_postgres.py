"""CI-only real service PostgreSQL gate. All connections fixed loopback fixture."""
import asyncio
import os
from pathlib import Path
import runpy
import tempfile

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

FIXTURE = "postgresql+psycopg2://metric_ci:metric_ci@127.0.0.1:5432/metric_watch_ci"
ASYNC_FIXTURE = "postgresql+asyncpg://metric_ci:metric_ci@127.0.0.1:5432/metric_watch_ci"
CSV = b"region,amount\nWest,100\nWest,100\nEast,50\nEast,100\n"


def migration_fixture():
    versions = Path(__file__).resolve().parents[1] / "alembic/versions"
    legacy = runpy.run_path(str(versions / "002_add_datasets.py"))
    migration = runpy.run_path(str(versions / "023_add_durable_dataset_artifacts.py"))
    engine = sa.create_engine(FIXTURE, connect_args={"connect_timeout": 5})
    try:
        with engine.begin() as conn:
            assert conn.exec_driver_sql("SELECT current_database()").scalar_one() == "metric_watch_ci"
            assert 0 < conn.exec_driver_sql("SELECT pg_database_size(current_database())").scalar_one() < 256 * 1024 * 1024
            assert not sa.inspect(conn).has_table("datasets"), "Fixture must be empty"
            with Operations.context(MigrationContext.configure(conn)):
                legacy["upgrade"]()
            conn.exec_driver_sql("INSERT INTO datasets (id,user_id,name,filename,file_path) VALUES ('legacy','owner','Legacy','legacy.csv','/tmp/nonexistent')")
            with Operations.context(MigrationContext.configure(conn)):
                migration["upgrade"]()
            assert conn.exec_driver_sql("SELECT id, user_id, database_backed FROM datasets").one() == ("legacy", "owner", False)
            assert conn.exec_driver_sql("SELECT id FROM dataset_artifact_guard").one() == (1,)
    finally:
        engine.dispose()


async def service_fixture():
    # Do not use any ambient DATABASE_URL, provider credentials, account or secret.
    with tempfile.TemporaryDirectory(prefix="metric-ci-") as root:
        os.environ["ENVIRONMENT"] = "test"
        os.environ["DATABASE_URL"] = ASYNC_FIXTURE
        os.environ["DATASET_DATABASE_ARTIFACTS_ENABLED"] = "true"
        os.environ["UPLOADS_DIR"] = root
        from app.config import get_settings
        from app.data.ingestion import IngestionError
        from app.models.dataset import Dataset, DatasetArtifact
        from app.services import dataset_service
        get_settings.cache_clear()
        engine = create_async_engine(ASYNC_FIXTURE, connect_args={"timeout": 5})
        session = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with session() as db:
                service = dataset_service.DatasetService(db)
                sample = await service.ingest_upload("probe-owner", "sales.csv", CSV)
                artifact = await db.get(DatasetArtifact, sample.id)
                size = artifact.size_bytes
                assert artifact.payload
                await service.delete_dataset(sample)
            # Actual service lock/check/upload path contends for exactly one slot.
            dataset_service._ARTIFACT_GLOBAL_QUOTA_BYTES = size
            async def reserve(owner):
                async with session() as db:
                    service = dataset_service.DatasetService(db)
                    try:
                        return (await service.ingest_upload(owner, "sales.csv", CSV)).id
                    except IngestionError as exc:
                        assert "quota" in str(exc), exc
                        return None
            results = await asyncio.gather(reserve("first"), reserve("second"))
            assert sum(r is not None for r in results) == 1, results
            item_id = next(r for r in results if r)
            async with session() as db:
                service = dataset_service.DatasetService(db)
                dataset = await db.get(Dataset, item_id)
                assert await service.get_dataset(item_id, "wrong-owner") is None
                preview = await service.preview_table(dataset)
                assert len(preview["rows_preview"]) == 4
                analysis = await service.analyze_dataset(dataset, operation="group_sum", group_by="region", measure="amount")
                assert analysis["rows"] == [{"region":"West","sum_amount":200},{"region":"East","sum_amount":150}]
                # A good stale file must never bypass corrupted authoritative bytes.
                stored = await db.get(DatasetArtifact, item_id)
                path = Path(root) / f"{item_id}.db"
                path.write_bytes(stored.payload)
                stored.payload = b"x" + stored.payload[1:]
                await db.commit()
                try:
                    await service.preview_table(dataset)
                except IngestionError as exc:
                    assert "integrity" in str(exc)
                else:
                    raise AssertionError("Corrupted database artifact was accepted")
                await service.delete_dataset(dataset)
                assert not path.exists()
                assert await db.get(DatasetArtifact, item_id) is None
            assert list(Path(root).glob("*.db")) == []
        finally:
            await engine.dispose()
            get_settings.cache_clear()


if __name__ == "__main__":
    migration_fixture()
    asyncio.run(service_fixture())
    print("PostgreSQL: migration, real-service concurrent quota, restart-equivalent private read, owner scope, corrupt blob rejection, deletion")
