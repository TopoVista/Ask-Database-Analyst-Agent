"""Exercise the tracked migration graph against an isolated in-memory schema."""

from contextlib import contextmanager
from io import StringIO
from pathlib import Path
import runpy
from unittest.mock import patch

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"
REPAIR = "021_reconcile_runtime_evidence_tables"
PRIOR = "020_add_plugin_connections"
TABLES = {"incident_notification_targets", "runtime_heartbeats", "workspace_audit_events"}
INDEXES = {
    "runtime_heartbeats": ("idx_runtime_heartbeats_component_updated", ["component", "updated_at"]),
    "workspace_audit_events": (
        "idx_workspace_audit_events_workspace_created",
        ["workspace_id", "created_at"],
    ),
    "incident_notification_targets": (
        "idx_incident_notification_targets_workspace_active",
        ["workspace_id", "is_active"],
    ),
}


def load_graph():
    modules = [runpy.run_path(str(path)) for path in sorted(VERSIONS.glob("*.py"))]
    revisions = {module["revision"]: module for module in modules}
    chain = []
    cursor = REPAIR
    while cursor is not None:
        module = revisions[cursor]
        chain.append(module)
        cursor = module["down_revision"]
    return list(reversed(chain))


@contextmanager
def exact_prior_schema():
    chain = load_graph()
    assert chain[-2]["revision"] == PRIOR
    engine = sa.create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            with Operations.context(MigrationContext.configure(connection)):
                for module in chain[:-1]:
                    module["upgrade"]()
                yield connection, chain[-1]
    finally:
        engine.dispose()


def test_exact_020_upgrade_creates_only_expected_relations_and_indexes():
    with exact_prior_schema() as (connection, repair):
        before = set(sa.inspect(connection).get_table_names())
        assert before.isdisjoint(TABLES)
        repair["upgrade"]()
        inspector = sa.inspect(connection)
        assert set(inspector.get_table_names()) - before == TABLES
        for name, columns, fks, unique, indexes in repair["_specs"]():
            actual = {column["name"]: column for column in inspector.get_columns(name)}
            assert set(actual) == {column.name for column in columns}
            for column in columns:
                assert actual[column.name]["nullable"] == column.nullable
                assert repair["_compatible_type"](
                    column.type, actual[column.name]["type"], "sqlite"
                )
            assert inspector.get_pk_constraint(name)["constrained_columns"] == ["id"]
            assert {
                tuple(item["column_names"]) for item in inspector.get_unique_constraints(name)
            } == {tuple(cols) for _, cols in unique}
            assert {
                (
                    tuple(item["constrained_columns"]),
                    item["referred_table"],
                    tuple(item["referred_columns"]),
                    item["options"]["ondelete"],
                )
                for item in inspector.get_foreign_keys(name)
            } == {(tuple(cols), target, tuple(refs), delete) for cols, target, refs, delete in fks}
            index_name, expected_columns = INDEXES[name]
            actual_indexes = {item["name"]: item for item in inspector.get_indexes(name)}
            assert actual_indexes[index_name]["column_names"] == expected_columns
            assert not actual_indexes[index_name]["unique"]


def test_mixed_compatible_existing_table_preserves_data_and_adds_only_missing_schema():
    with exact_prior_schema() as (connection, repair):
        connection.exec_driver_sql(
            "CREATE TABLE runtime_heartbeats(id CHAR(32) NOT NULL PRIMARY KEY, "
            "component VARCHAR(32) NOT NULL, instance_key VARCHAR(64) NOT NULL, "
            "updated_at DATETIME NOT NULL, UNIQUE(component,instance_key))"
        )
        connection.exec_driver_sql(
            "INSERT INTO runtime_heartbeats VALUES (?,?,?,?)",
            ("c" * 32, "worker", "d" * 64, "2026-12-26 00:00:00"),
        )
        before = set(sa.inspect(connection).get_table_names())
        repair["upgrade"]()
        assert set(sa.inspect(connection).get_table_names()) - before == TABLES - {
            "runtime_heartbeats"
        }
        assert connection.exec_driver_sql(
            "SELECT component,instance_key FROM runtime_heartbeats"
        ).all() == [("worker", "d" * 64)]
        assert INDEXES["runtime_heartbeats"][0] in {
            item["name"] for item in sa.inspect(connection).get_indexes("runtime_heartbeats")
        }

        statements = []

        def record(_conn, _cursor, statement, _params, _context, _many):
            statements.append(statement)

        sa.event.listen(connection, "before_cursor_execute", record)
        try:
            repair["upgrade"]()
        finally:
            sa.event.remove(connection, "before_cursor_execute", record)
        assert not any(
            statement.lstrip()
            .upper()
            .startswith(("CREATE ", "ALTER ", "DROP ", "INSERT ", "UPDATE ", "DELETE FROM "))
            for statement in statements
        )


def test_repeat_repairs_missing_indexes_preserves_rows_and_previous_schema():
    with exact_prior_schema() as (connection, repair):
        connection.exec_driver_sql(
            "INSERT INTO users (id, clerk_id, email) VALUES (?, ?, ?)",
            ("a" * 32, "qa-user", "qa@example.invalid"),
        )
        connection.exec_driver_sql(
            "INSERT INTO workspaces (id,name) VALUES (?,?)", ("b" * 32, "qa-workspace")
        )
        repair["upgrade"]()
        connection.exec_driver_sql(
            "INSERT INTO runtime_heartbeats VALUES (?,?,?,?)",
            ("c" * 32, "worker", "d" * 64, "2026-12-26 00:00:00"),
        )
        connection.exec_driver_sql(
            "INSERT INTO workspace_audit_events VALUES (?,?,?,?,?,?,?,?)",
            (
                "e" * 32,
                "b" * 32,
                "a" * 32,
                "qa.record",
                "fixture",
                "synthetic",
                "{}",
                "2026-12-26 00:00:00",
            ),
        )
        connection.exec_driver_sql(
            "INSERT INTO incident_notification_targets VALUES (?,?,?,?,?,?,?,?)",
            (
                "f" * 32,
                "b" * 32,
                "a" * 32,
                "slack",
                "qa-fixture-channel",
                1,
                "2026-12-26 00:00:00",
                "2026-12-26 00:00:00",
            ),
        )
        connection.exec_driver_sql("DROP INDEX idx_runtime_heartbeats_component_updated")
        repair["downgrade"]()
        repair["upgrade"]()
        repair["upgrade"]()
        assert connection.exec_driver_sql("SELECT count(*) FROM users").scalar_one() == 1
        assert connection.exec_driver_sql("SELECT count(*) FROM workspaces").scalar_one() == 1
        assert connection.exec_driver_sql(
            "SELECT component,instance_key FROM runtime_heartbeats"
        ).all() == [("worker", "d" * 64)]
        assert connection.exec_driver_sql(
            "SELECT event_type FROM workspace_audit_events"
        ).all() == [("qa.record",)]
        assert connection.exec_driver_sql(
            "SELECT channel FROM incident_notification_targets"
        ).all() == [("qa-fixture-channel",)]
        assert INDEXES["runtime_heartbeats"][0] in {
            item["name"] for item in sa.inspect(connection).get_indexes("runtime_heartbeats")
        }
        with pytest.raises(sa.exc.IntegrityError):
            connection.exec_driver_sql(
                "INSERT INTO runtime_heartbeats VALUES (?,?,?,?)",
                ("1" * 32, "worker", "d" * 64, "2026-12-26 00:00:00"),
            )


@pytest.mark.parametrize(
    "kind", ["wrong_columns", "partial_unique", "restrictive_check", "custom_trigger"]
)
def test_preflight_rejects_incompatible_relations_without_emitting_ddl(kind):
    with exact_prior_schema() as (connection, repair):
        if kind == "wrong_columns":
            connection.exec_driver_sql(
                "CREATE TABLE runtime_heartbeats (id TEXT PRIMARY KEY, note TEXT)"
            )
            connection.exec_driver_sql(
                "INSERT INTO runtime_heartbeats VALUES ('synthetic','preserve')"
            )
        else:
            extra = " CHECK(component='worker')" if kind == "restrictive_check" else ""
            unique = ", UNIQUE(component,instance_key)" if kind != "partial_unique" else ""
            connection.exec_driver_sql(
                "CREATE TABLE runtime_heartbeats(id CHAR(32) NOT NULL PRIMARY KEY, component VARCHAR(32) NOT NULL"
                + extra
                + ", instance_key VARCHAR(64) NOT NULL, updated_at DATETIME NOT NULL"
                + unique
                + ")"
            )
            if kind == "partial_unique":
                connection.exec_driver_sql(
                    "CREATE UNIQUE INDEX uq_runtime_heartbeat_instance ON runtime_heartbeats(component,instance_key) WHERE component='worker'"
                )
            elif kind == "custom_trigger":
                connection.exec_driver_sql(
                    "CREATE TRIGGER bad BEFORE INSERT ON runtime_heartbeats BEGIN SELECT RAISE(ABORT,'blocked'); END"
                )
        before = set(sa.inspect(connection).get_table_names())
        schema_objects = "SELECT type, name, sql FROM sqlite_master WHERE tbl_name='runtime_heartbeats' ORDER BY type,name"
        before_objects = connection.exec_driver_sql(schema_objects).all()
        with pytest.raises(RuntimeError, match="incompatible"):
            repair["upgrade"]()
        assert set(sa.inspect(connection).get_table_names()) == before
        assert connection.exec_driver_sql(schema_objects).all() == before_objects
        if kind == "wrong_columns":
            assert connection.exec_driver_sql("SELECT * FROM runtime_heartbeats").all() == [
                ("synthetic", "preserve")
            ]


def test_postgresql_new_relation_ddl_compiles_without_destructive_statements():
    # This is DDL compilation only. It does not connect to any PostgreSQL server
    # or attest to the execution of the catalog compatibility preflight.
    repair = load_graph()[-1]
    buffer = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buffer}
    )

    class EmptyInspector:
        def has_table(self, _name):
            return False

    with Operations.context(context), patch.object(sa, "inspect", return_value=EmptyInspector()):
        repair["upgrade"]()
    sql = buffer.getvalue().upper()
    assert sql.count("CREATE TABLE ") == 3
    assert not any(
        line.lstrip().startswith(("DROP ", "ALTER ", "DELETE FROM ")) for line in sql.splitlines()
    )
    for name in TABLES:
        assert f"CREATE TABLE {name.upper()}" in sql
        assert f"CREATE INDEX {INDEXES[name][0].upper()}" in sql
    assert "ON DELETE SET NULL" in sql and "ON DELETE CASCADE" in sql
    assert "UNIQUE (COMPONENT, INSTANCE_KEY)" in sql
    assert "UNIQUE (WORKSPACE_ID, OWNER_USER_ID, PLUGIN_ID, CHANNEL)" in sql
    assert "TIMESTAMP WITH TIME ZONE" in sql and " UUID" in sql


def test_repair_specs_match_current_orm_model_columns_constraints_and_indexes():
    from sqlalchemy.dialects import postgresql
    from app.models.metrictrace import (
        IncidentNotificationTarget,
        RuntimeHeartbeat,
        WorkspaceAuditEvent,
    )

    models = {
        model.__tablename__: model.__table__
        for model in (IncidentNotificationTarget, RuntimeHeartbeat, WorkspaceAuditEvent)
    }
    dialect = postgresql.dialect()
    for name, columns, fks, unique, indexes in load_graph()[-1]["_specs"]():
        table = models[name]
        assert {column.name for column in columns} == set(table.columns.keys())
        for column in columns:
            actual = table.columns[column.name]
            assert column.nullable == actual.nullable
            assert column.primary_key == actual.primary_key
            assert column.type.compile(dialect=dialect) == actual.type.compile(dialect=dialect)
        assert {
            (
                tuple(item.column_keys),
                item.elements[0].target_fullname.split(".")[0],
                tuple(element.target_fullname.split(".")[-1] for element in item.elements),
                item.ondelete,
            )
            for item in table.foreign_key_constraints
        } == {(tuple(cols), target, tuple(refs), delete) for cols, target, refs, delete in fks}
        assert {
            (item.name, tuple(item.columns.keys()))
            for item in table.constraints
            if isinstance(item, sa.UniqueConstraint)
        } == {(key, tuple(cols)) for key, cols in unique}
        assert {(item.name, tuple(item.columns.keys())) for item in table.indexes} == {
            (key, tuple(cols)) for key, cols in indexes
        }
