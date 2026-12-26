"""Create previously mapped but unmigrated metric runtime evidence tables.

Revision ID: 021_reconcile_runtime_evidence_tables
Revises: 020_add_plugin_connections

Existing compatible tables and all data remain untouched. Incompatible
pre-existing schema fails closed; no destructive repair or downgrade.
"""

from alembic import op
import sqlalchemy as sa

revision = "021_reconcile_runtime_evidence_tables"
down_revision = "020_add_plugin_connections"
branch_labels = None
depends_on = None


def _uuid(name, nullable=False, primary=False):
    return sa.Column(name, sa.Uuid(), nullable=nullable, primary_key=primary)


def _date(name):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def _text(name, length):
    return sa.Column(name, sa.String(length), nullable=False)


def _specs():
    return [
        (
            "workspace_audit_events",
            [
                _uuid("id", primary=True),
                _uuid("workspace_id"),
                _uuid("actor_user_id", nullable=True),
                _text("event_type", 96),
                _text("resource_type", 64),
                _text("resource_id", 64),
                sa.Column("metadata_json", sa.JSON(), nullable=False),
                _date("created_at"),
            ],
            [
                (["workspace_id"], "workspaces", ["id"], "CASCADE"),
                (["actor_user_id"], "users", ["id"], "SET NULL"),
            ],
            [],
            [("idx_workspace_audit_events_workspace_created", ["workspace_id", "created_at"])],
        ),
        (
            "runtime_heartbeats",
            [
                _uuid("id", primary=True),
                _text("component", 32),
                _text("instance_key", 64),
                _date("updated_at"),
            ],
            [],
            [("uq_runtime_heartbeat_instance", ["component", "instance_key"])],
            [("idx_runtime_heartbeats_component_updated", ["component", "updated_at"])],
        ),
        (
            "incident_notification_targets",
            [
                _uuid("id", primary=True),
                _uuid("workspace_id"),
                _uuid("owner_user_id"),
                _text("plugin_id", 64),
                _text("channel", 255),
                sa.Column("is_active", sa.Boolean(), nullable=False),
                _date("created_at"),
                _date("updated_at"),
            ],
            [
                (["workspace_id"], "workspaces", ["id"], "CASCADE"),
                (["owner_user_id"], "users", ["id"], "CASCADE"),
            ],
            [
                (
                    "uq_incident_notification_target",
                    ["workspace_id", "owner_user_id", "plugin_id", "channel"],
                )
            ],
            [("idx_incident_notification_targets_workspace_active", ["workspace_id", "is_active"])],
        ),
    ]


def _compatible_type(expected, actual, dialect):
    if isinstance(expected, sa.Uuid):
        return isinstance(actual, sa.Uuid) or (
            dialect == "sqlite" and isinstance(actual, sa.CHAR) and actual.length == 32
        )
    if isinstance(expected, sa.String):
        return (
            isinstance(actual, sa.String)
            and not isinstance(actual, sa.Text)
            and actual.length == expected.length
        )
    if isinstance(expected, sa.DateTime):
        return isinstance(actual, sa.DateTime) and (
            dialect == "sqlite" or actual.timezone == expected.timezone
        )
    if isinstance(expected, sa.JSON):
        return isinstance(actual, sa.JSON)
    if isinstance(expected, sa.Boolean):
        return isinstance(actual, sa.Boolean)
    return False


def _incompatible(name):
    raise RuntimeError(
        f"Pre-existing {name} schema is incompatible; preservation requires explicit operator review."
    )


def _check_existing(inspector, name, columns, fks, unique, indexes, dialect):
    actual = {column["name"]: column for column in inspector.get_columns(name)}
    if set(actual) != {column.name for column in columns}:
        _incompatible(name)
    for column in columns:
        other = actual[column.name]
        if (
            bool(other["nullable"]) != column.nullable
            or not _compatible_type(column.type, other["type"], dialect)
            or other.get("computed") is not None
            or other.get("identity") is not None
        ):
            _incompatible(name)
    if inspector.get_pk_constraint(name).get("constrained_columns") != ["id"]:
        _incompatible(name)
    # No expected CHECK constraints; unknown restrictions can fail routine
    # worker/scheduler writes despite matching columns. Non-destructive HOLD.
    if inspector.get_check_constraints(name):
        _incompatible(name)
    if dialect == "sqlite":
        custom = (
            op.get_bind()
            .execute(
                sa.text(
                    "SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name=:table LIMIT 1"
                ),
                {"table": name},
            )
            .first()
        )
        if custom:
            _incompatible(name)
    for fk in inspector.get_foreign_keys(name):
        if fk.get("referred_schema") not in (None, inspector.default_schema_name):
            _incompatible(name)
    actual_fks = {
        (
            tuple(fk["constrained_columns"]),
            fk["referred_table"],
            tuple(fk["referred_columns"]),
            str(fk.get("options", {}).get("ondelete", "")).upper(),
        )
        for fk in inspector.get_foreign_keys(name)
    }
    if actual_fks != {(tuple(c), table, tuple(r), delete) for c, table, r, delete in fks}:
        _incompatible(name)
    actual_unique = {tuple(item["column_names"]) for item in inspector.get_unique_constraints(name)}
    actual_indexes = inspector.get_indexes(name)
    for item in actual_indexes:
        if item["unique"] or item["name"] in {key for key, _ in indexes}:
            opts = item.get("dialect_options", {})
            if (
                any(opts.get(key) is not None for key in ("postgresql_where", "sqlite_where"))
                or any(col is None for col in item["column_names"])
                or opts.get("postgresql_using", "btree") != "btree"
            ):
                _incompatible(name)
    if dialect == "postgresql":
        # Inspector alone cannot prove whether a partial/invalid index or a
        # NOT VALID/deferrable constraint enforces the expected semantics.
        conn = op.get_bind()
        bad = conn.execute(
            sa.text("""
            SELECT 1 FROM pg_catalog.pg_index i
            JOIN pg_catalog.pg_class t ON t.oid=i.indrelid
            JOIN pg_catalog.pg_class idx ON idx.oid=i.indexrelid
            JOIN pg_catalog.pg_namespace ns ON ns.oid=t.relnamespace
            JOIN pg_catalog.pg_am am ON am.oid=idx.relam
            WHERE ns.nspname=current_schema() AND t.relname=:table
              AND (i.indisunique OR idx.relname = ANY(:names))
              AND (i.indpred IS NOT NULL OR i.indexprs IS NOT NULL
                   OR NOT i.indisvalid OR NOT i.indisready OR NOT i.indislive
                   OR NOT i.indimmediate OR am.amname<>'btree')
            LIMIT 1
        """),
            {"table": name, "names": [key for key, _ in indexes]},
        ).first()
        bad_constraint = conn.execute(
            sa.text("""
            SELECT 1 FROM pg_catalog.pg_constraint c
            JOIN pg_catalog.pg_class t ON t.oid=c.conrelid
            JOIN pg_catalog.pg_namespace ns ON ns.oid=t.relnamespace
            LEFT JOIN pg_catalog.pg_class target ON target.oid=c.confrelid
            WHERE ns.nspname=current_schema() AND t.relname=:table
              AND (c.contype IN ('c','x') OR (c.contype IN ('p','u','f') AND
              (NOT c.convalidated OR c.condeferrable OR
               (c.contype='f' AND target.relnamespace<>t.relnamespace))))
            LIMIT 1
        """),
            {"table": name},
        ).first()
        semantics = conn.execute(
            sa.text("""
            SELECT 1 FROM pg_catalog.pg_class t
            JOIN pg_catalog.pg_namespace ns ON ns.oid=t.relnamespace
            WHERE ns.nspname=current_schema() AND t.relname=:table
              AND (t.relkind<>'r' OR t.relrowsecurity OR t.relforcerowsecurity
                   OR EXISTS (SELECT 1 FROM pg_catalog.pg_trigger trg WHERE trg.tgrelid=t.oid AND NOT trg.tgisinternal)
                   OR EXISTS (SELECT 1 FROM pg_catalog.pg_rewrite rw WHERE rw.ev_class=t.oid)
                   OR EXISTS (SELECT 1 FROM pg_catalog.pg_attribute a WHERE a.attrelid=t.oid AND a.attnum>0 AND NOT a.attisdropped
                       AND (a.attidentity<>'' OR a.attgenerated<>'')))
            LIMIT 1
        """),
            {"table": name},
        ).first()
        if bad or bad_constraint or semantics:
            _incompatible(name)
    actual_unique |= {tuple(item["column_names"]) for item in actual_indexes if item["unique"]}
    if actual_unique != {tuple(cols) for _, cols in unique}:
        _incompatible(name)
    named = {item["name"]: item for item in actual_indexes}
    missing_indexes = []
    for expected_name, cols in indexes:
        if expected_name in named:
            item = named[expected_name]
            if item["column_names"] != cols or item["unique"]:
                _incompatible(name)
        else:
            # Reconcile after every existing table has passed inspection.
            missing_indexes.append((expected_name, cols))
    return missing_indexes


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    dialect = conn.dialect.name
    missing_tables = []
    missing_indexes = []
    # Inspect all existing relations before emitting any DDL, including on
    # databases where DDL is not reliably transactional (e.g. SQLite).
    for name, columns, fks, unique, indexes in _specs():
        if inspector.has_table(name):
            missing_indexes.extend(
                (name, key, cols)
                for key, cols in _check_existing(
                    inspector, name, columns, fks, unique, indexes, dialect
                )
            )
        else:
            missing_tables.append((name, columns, fks, unique, indexes))
    for name, columns, fks, unique, indexes in missing_tables:
        constraints = [
            sa.ForeignKeyConstraint(cols, [f"{table}.{col}" for col in target], ondelete=delete)
            for cols, table, target, delete in fks
        ]
        constraints.extend(sa.UniqueConstraint(*cols, name=key) for key, cols in unique)
        op.create_table(name, *columns, *constraints)
        for key, cols in indexes:
            op.create_index(key, name, cols)
    for name, key, cols in missing_indexes:
        op.create_index(key, name, cols)


def downgrade():
    # These tables map models already used by the previous app version and may
    # have predated this repair. Retain all tables, indexes and data.
    pass
