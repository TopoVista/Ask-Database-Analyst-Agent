"""Add bounded durable upload artifacts without rewriting legacy files."""
from alembic import op
import sqlalchemy as sa

revision = "023_add_durable_dataset_artifacts"
down_revision = "022_add_metric_watch_policy"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("datasets", sa.Column("database_backed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "dataset_artifacts",
        sa.Column("dataset_id", sa.String(36), sa.ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("payload", sa.LargeBinary(), nullable=False),
        sa.CheckConstraint("size_bytes > 0 AND size_bytes <= 1048576", name="ck_dataset_artifact_size"),
        sa.CheckConstraint("length(payload) = size_bytes", name="ck_dataset_artifact_payload_size"),
    )
    guard = op.create_table(
        "dataset_artifact_guard",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.CheckConstraint("id = 1", name="ck_dataset_artifact_guard_singleton"),
    )
    op.bulk_insert(guard, [{"id": 1}])


def downgrade():
    # Dropping stored artifacts would destroy user uploads.
    raise RuntimeError("Export durable datasets before downgrading this migration.")
