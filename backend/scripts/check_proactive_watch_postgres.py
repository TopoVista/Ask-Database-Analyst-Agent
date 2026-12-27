"""Disposable CI-only PostgreSQL proof of migration 022. Never use DATABASE_URL."""
from pathlib import Path
import runpy

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

# Fixed loopback-only GitHub Actions service; never accepts a runtime secret or URL.
FIXTURE = "postgresql+psycopg2://metric_ci:metric_ci@127.0.0.1:5432/metric_watch_ci"


def main():
    migration_path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "022_add_metric_watch_policy.py"
    migration = runpy.run_path(str(migration_path))
    assert migration["down_revision"] == "021_reconcile_runtime_evidence_tables"
    engine = sa.create_engine(FIXTURE, connect_args={"connect_timeout": 5})
    try:
        with engine.begin() as conn:
            assert conn.exec_driver_sql("SELECT current_database()").scalar_one() == "metric_watch_ci"
            assert not sa.inspect(conn).has_table("metric_observation_schedules"), "Fixture must be empty"
            conn.exec_driver_sql("CREATE TABLE metric_observation_schedules (id INTEGER PRIMARY KEY, interval_seconds INTEGER NOT NULL)")
            conn.exec_driver_sql("INSERT INTO metric_observation_schedules (id, interval_seconds) VALUES (1, 300)")
            with Operations.context(MigrationContext.configure(conn)):
                migration["upgrade"]()
            assert conn.exec_driver_sql("SELECT id, interval_seconds, alert_policy FROM metric_observation_schedules").one() == (1, 300, None)
            table = sa.Table("metric_observation_schedules", sa.MetaData(), autoload_with=conn)
            policy = {"operator": "above", "threshold": "20.5", "max_age_seconds": 300, "destination": "in_app"}
            conn.execute(table.update().where(table.c.id == 1).values(alert_policy=policy))
            assert conn.execute(sa.select(table.c.alert_policy).where(table.c.id == 1)).scalar_one() == policy
            conn.execute(table.insert().values(id=2, interval_seconds=600))
            assert conn.execute(sa.select(table.c.alert_policy).where(table.c.id == 2)).scalar_one() is None
        print("PostgreSQL watch migration: preserved existing schedule, JSON roundtrip, new schedule defaults off")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
