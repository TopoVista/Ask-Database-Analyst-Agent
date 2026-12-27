from pathlib import Path
import runpy

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_additive_artifact_migration_preserves_legacy_rows_and_caps_binary_size():
    migration = runpy.run_path(str(Path(__file__).resolve().parents[2] / "alembic/versions/023_add_durable_dataset_artifacts.py"))
    assert migration["down_revision"] == "022_add_metric_watch_policy"
    engine = sa.create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        conn.exec_driver_sql("CREATE TABLE datasets (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(36) NOT NULL)")
        conn.exec_driver_sql("INSERT INTO datasets VALUES ('legacy','owner')")
        with Operations.context(MigrationContext.configure(conn)):
            migration["upgrade"]()
        assert conn.exec_driver_sql("SELECT id, user_id, database_backed FROM datasets").one() == ("legacy", "owner", 0)
        assert conn.exec_driver_sql("SELECT id FROM dataset_artifact_guard").one() == (1,)
        assert conn.exec_driver_sql("SELECT count(*) FROM dataset_artifacts").scalar_one() == 0
        with pytest.raises(sa.exc.IntegrityError):
            conn.exec_driver_sql("INSERT INTO dataset_artifacts VALUES ('legacy', 2, 'abc', X'01')")
        with pytest.raises(sa.exc.IntegrityError):
            conn.exec_driver_sql("INSERT INTO dataset_artifacts VALUES ('legacy', 1048577, 'abc', zeroblob(1048577))")
        conn.exec_driver_sql("INSERT INTO dataset_artifacts VALUES ('legacy', 1, 'abc', X'01')")
        conn.exec_driver_sql("DELETE FROM datasets WHERE id='legacy'")
        assert conn.exec_driver_sql("SELECT count(*) FROM dataset_artifacts").scalar_one() == 0
    engine.dispose()
