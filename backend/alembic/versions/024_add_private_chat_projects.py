"""Private database-bound chat collections; preserve every existing session."""

from alembic import op
import sqlalchemy as sa

revision = "024_add_private_chat_projects"
down_revision = "023_add_durable_dataset_artifacts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "chat_projects",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("connection_id", sa.Uuid(), sa.ForeignKey("db_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_chat_projects_user_id", "chat_projects", ["user_id"])
    if op.get_bind().dialect.name == "sqlite":
        # SQLite permits an ADD COLUMN with a nullable REFERENCES constraint.
        # Never recreate query_sessions: dropping its parent table could
        # cascade-delete historical turns when foreign keys are enabled.
        op.execute("ALTER TABLE query_sessions ADD COLUMN project_id CHAR(32) REFERENCES chat_projects(id) ON DELETE SET NULL")
    else:
        op.add_column("query_sessions", sa.Column("project_id", sa.Uuid(), nullable=True))
        op.create_foreign_key("fk_query_sessions_chat_project", "query_sessions", "chat_projects", ["project_id"], ["id"], ondelete="SET NULL")
    op.create_index("idx_sessions_project_id", "query_sessions", ["project_id"])


def downgrade():
    raise RuntimeError("Export private project associations before downgrading.")
