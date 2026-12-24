"""Add disabled-by-default small immutable metadata DB snapshot store.

Revision ID: 022_add_small_snapshot_byte_store
Revises: 021_reconcile_runtime_evidence_tables
"""
from alembic import op
import sqlalchemy as sa

revision = "022_add_small_snapshot_byte_store"
down_revision = "021_reconcile_runtime_evidence_tables"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("dataset_versions") as batch:
        batch.add_column(sa.Column("storage_backend", sa.String(32), nullable=True))
        batch.add_column(sa.Column("capture_job_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key("fk_dataset_version_capture_job", "durable_jobs", ["capture_job_id"], ["id"])
        batch.create_unique_constraint("uq_dataset_version_capture_job", ["capture_job_id"])
    op.create_table("snapshot_byte_quotas",
        sa.Column("scope",sa.String(64),primary_key=True),
        sa.Column("limit_bytes",sa.BigInteger(),nullable=False),
        sa.Column("used_bytes",sa.BigInteger(),nullable=False),
        sa.CheckConstraint("limit_bytes > 0 AND used_bytes >= 0 AND used_bytes <= limit_bytes",name="ck_snapshot_byte_quota"),
    )
    op.create_table("snapshot_byte_objects",
        sa.Column("workspace_id",sa.Uuid(),sa.ForeignKey("workspaces.id"),primary_key=True),
        sa.Column("dataset_version_id",sa.Uuid(),sa.ForeignKey("dataset_versions.id"),primary_key=True),
        sa.Column("object_key",sa.String(256),primary_key=True),
        sa.Column("body",sa.LargeBinary(),nullable=False),
        sa.Column("sha256",sa.String(64),nullable=False),
        sa.Column("byte_size",sa.BigInteger(),nullable=False),
        sa.UniqueConstraint("workspace_id","object_key",name="uq_snapshot_object_key"),
        sa.CheckConstraint("byte_size > 0 AND byte_size <= 4194304 AND length(body) = byte_size",name="ck_snapshot_object_bytes"),
    )

def downgrade():
    # No downgrade path may silently destroy immutable evidence or provenance.
    conn=op.get_bind()
    if conn.execute(sa.text("SELECT count(*) FROM snapshot_byte_objects")).scalar() or conn.execute(sa.text("SELECT count(*) FROM dataset_versions WHERE storage_backend IS NOT NULL OR capture_job_id IS NOT NULL")).scalar():
        raise RuntimeError("Durable snapshot evidence exists; preserve it before any downgrade.")
    op.drop_table("snapshot_byte_objects")
    op.drop_table("snapshot_byte_quotas")
    with op.batch_alter_table("dataset_versions") as batch:
        batch.drop_constraint("uq_dataset_version_capture_job",type_="unique")
        batch.drop_constraint("fk_dataset_version_capture_job",type_="foreignkey")
        batch.drop_column("capture_job_id")
        batch.drop_column("storage_backend")
