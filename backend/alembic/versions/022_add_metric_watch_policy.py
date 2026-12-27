"""Add optional owner-configured KPI watch policy to observation schedule."""
from alembic import op
import sqlalchemy as sa

revision = "022_add_metric_watch_policy"
down_revision = "021_reconcile_runtime_evidence_tables"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("metric_observation_schedules", sa.Column("alert_policy", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("metric_observation_schedules", "alert_policy")
