"""add evidence-bound metric incidents

Revision ID: 016_add_metric_incidents
Revises: 015_add_cdc_checkpoints
"""
from alembic import op
import sqlalchemy as sa

revision = "016_add_metric_incidents"
down_revision = "015_add_cdc_checkpoints"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("metric_incidents", sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("workspace_id", sa.Uuid(), nullable=False), sa.Column("title", sa.String(255), nullable=False), sa.Column("status", sa.String(24), nullable=False), sa.Column("evidence_fingerprint", sa.String(64), nullable=False), sa.Column("evidence", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False), sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"), sa.UniqueConstraint("workspace_id", "evidence_fingerprint", name="uq_incident_evidence"))
    op.create_index("idx_metric_incidents_workspace_status", "metric_incidents", ["workspace_id", "status"])

def downgrade():
    op.drop_index("idx_metric_incidents_workspace_status", table_name="metric_incidents")
    op.drop_table("metric_incidents")
