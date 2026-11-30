"""expand Alembic revision storage before long revision identifiers

Revision ID: 013a_expand_alembic_version
Revises: 013_add_metric_lineage_snapshots

Alembic's default PostgreSQL version table uses ``VARCHAR(32)``. The revisions
starting at 014 use descriptive identifiers longer than that limit, so the
version update that follows their DDL would fail and prevent the service from
starting. This short bridge revision expands the storage before those revisions
are applied.
"""
from alembic import op


revision = "013a_expand_alembic_version"
down_revision = "013_add_metric_lineage_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(255)")


def downgrade() -> None:
    # Do not shrink this column: existing revision identifiers exceed 32 chars.
    pass
