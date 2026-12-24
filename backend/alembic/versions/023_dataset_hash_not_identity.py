"""Keep manifest integrity hashes independent of observation identity.

Revision ID: 023_dataset_hash_not_identity
Revises: 022_add_small_snapshot_byte_store
"""
from alembic import op
import sqlalchemy as sa

revision = "023_dataset_hash_not_identity"
down_revision = "022_add_small_snapshot_byte_store"
branch_labels = None
depends_on = None

TABLE = "dataset_versions"
HASH = "content_hash"
NAME = "uq_dataset_versions_content_hash"
NAMING = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def _connection():
    bind = op.get_bind()
    dialect = bind.dialect.name
    if dialect == "postgresql":
        # Serialize the constraint transition with a bounded lock wait; never
        # run a delete or rewrite. A busy service must retry in a maintenance window.
        bind.execute(sa.text("SET LOCAL lock_timeout = '5s'"))
        bind.execute(sa.text("LOCK TABLE dataset_versions IN ACCESS EXCLUSIVE MODE"))
    elif dialect == "sqlite":
        # Alembic's SQLite batch recreates the table. Do not let enabled
        # cascading FKs, custom triggers or unreflected checks destroy evidence.
        if bind.execute(sa.text("PRAGMA foreign_keys")).scalar():
            raise RuntimeError("SQLite batch migration requires a maintenance connection with foreign_keys disabled.")
        if bind.execute(sa.text(
            "SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name=:table LIMIT 1"
        ), {"table": TABLE}).first():
            raise RuntimeError("Unexpected dataset_versions trigger; preserve it before migrating.")
        if sa.inspect(bind).get_check_constraints(TABLE):
            raise RuntimeError("Unexpected dataset_versions CHECK; preserve it before migrating.")
    else:
        raise RuntimeError("Unsupported dataset hash migration dialect.")
    return bind


def _hash_constraint(bind):
    inspector = sa.inspect(bind)
    matches = [c for c in inspector.get_unique_constraints(TABLE) if c["column_names"] == [HASH]]
    # A standalone custom unique index is not part of the historical schema.
    # Refuse to guess which constraints an operator intended.
    if any(
        idx.get("unique") and idx.get("column_names") == [HASH]
        and not idx.get("duplicates_constraint")
        for idx in inspector.get_indexes(TABLE)
    ):
        raise RuntimeError("Unexpected standalone unique dataset hash index.")
    if len(matches) != 1:
        raise RuntimeError("Expected exactly one historical dataset hash constraint.")
    return matches[0]["name"]


def upgrade():
    bind = _connection()
    name = _hash_constraint(bind)
    if bind.dialect.name == "postgresql":
        if not name:
            raise RuntimeError("Historical dataset hash constraint has no name.")
        op.drop_constraint(name, TABLE, type_="unique")
    else:
        with op.batch_alter_table(TABLE, naming_convention=NAMING) as batch:
            batch.drop_constraint(name or NAME, type_="unique")


def downgrade():
    bind = _connection()
    if bind.execute(sa.text(
        "SELECT 1 FROM dataset_versions GROUP BY content_hash HAVING count(*) > 1 LIMIT 1"
    )).first():
        raise RuntimeError("Duplicate manifest digests represent retained observations; refusing lossy downgrade.")
    # Restore the old uniqueness semantics only if all observations can survive.
    with op.batch_alter_table(TABLE, naming_convention=NAMING) as batch:
        batch.create_unique_constraint(NAME, [HASH])
