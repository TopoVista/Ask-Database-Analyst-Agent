from pathlib import Path
import runpy

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_policy_migration_is_additive_and_defaults_off():
    path = Path(__file__).resolve().parents[2] / "alembic" / "versions"
    migration = runpy.run_path(str(path / "022_add_metric_watch_policy.py"))
    assert migration["down_revision"] == "021_reconcile_runtime_evidence_tables"
    engine = sa.create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE metric_observation_schedules (id INTEGER PRIMARY KEY, interval_seconds INTEGER)")
        conn.exec_driver_sql("INSERT INTO metric_observation_schedules VALUES (1, 300)")
        with Operations.context(MigrationContext.configure(conn)):
            migration["upgrade"]()
        assert conn.exec_driver_sql("SELECT id, interval_seconds, alert_policy FROM metric_observation_schedules").one() == (1, 300, None)
    engine.dispose()
