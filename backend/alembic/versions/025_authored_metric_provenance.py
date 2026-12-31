"""Add dormant, version-bound provenance for future manual metric authoring."""
from alembic import op
import sqlalchemy as sa

revision = "025_authored_metric_provenance"
down_revision = "024_add_private_chat_projects"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "authored_metric_definitions",
        sa.Column("definition_id", sa.Uuid(), sa.ForeignKey("metric_definitions.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_id", sa.Uuid(), sa.ForeignKey("metric_sources.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reference_version_id", sa.Uuid(), sa.ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reference_content_hash", sa.String(64), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("template_hash", sa.String(64), nullable=False),
        sa.Column("scope", sa.JSON(), nullable=False),
        sa.Column("template", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "request_id", name="uq_authored_definition_request"),
    )


def downgrade():
    raise RuntimeError("Export authored metric provenance before downgrading.")
