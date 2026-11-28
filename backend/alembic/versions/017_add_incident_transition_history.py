"""add incident transition evidence

Revision ID: 017_add_incident_transition_history
Revises: 016_add_metric_incidents
"""
from alembic import op
import sqlalchemy as sa

revision = "017_add_incident_transition_history"
down_revision = "016_add_metric_incidents"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("metric_incidents") as batch:
        batch.add_column(sa.Column("transition_history", sa.JSON(), nullable=False, server_default="[]"))

def downgrade():
    with op.batch_alter_table("metric_incidents") as batch:
        batch.drop_column("transition_history")
