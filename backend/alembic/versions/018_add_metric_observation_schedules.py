"""add durable metric observation schedules

Revision ID: 018_add_metric_observation_schedules
Revises: 017_add_incident_transition_history
"""
from alembic import op
import sqlalchemy as sa


revision = "018_add_metric_observation_schedules"
down_revision = "017_add_incident_transition_history"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "metric_observation_schedules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("definition_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_enqueued_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["definition_id"], ["metric_definitions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["metric_sources.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("workspace_id", "definition_id", "source_id", name="uq_metric_observation_schedule_target"),
    )
    op.create_index(
        "idx_metric_observation_schedules_due",
        "metric_observation_schedules",
        ["is_active", "last_enqueued_at"],
    )
    with op.batch_alter_table("metric_observations") as batch:
        batch.add_column(sa.Column("schedule_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("durable_job_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_metric_observations_schedule_id",
            "metric_observation_schedules",
            ["schedule_id"], ["id"], ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "fk_metric_observations_durable_job_id",
            "durable_jobs",
            ["durable_job_id"], ["id"], ondelete="SET NULL",
        )
        batch.create_unique_constraint("uq_metric_observations_durable_job", ["durable_job_id"])
    op.create_index(
        "idx_metric_observations_schedule_created",
        "metric_observations",
        ["schedule_id", "created_at"],
    )


def downgrade():
    op.drop_index("idx_metric_observations_schedule_created", table_name="metric_observations")
    with op.batch_alter_table("metric_observations") as batch:
        batch.drop_constraint("uq_metric_observations_durable_job", type_="unique")
        batch.drop_constraint("fk_metric_observations_durable_job_id", type_="foreignkey")
        batch.drop_constraint("fk_metric_observations_schedule_id", type_="foreignkey")
        batch.drop_column("durable_job_id")
        batch.drop_column("schedule_id")
    op.drop_index("idx_metric_observation_schedules_due", table_name="metric_observation_schedules")
    op.drop_table("metric_observation_schedules")
