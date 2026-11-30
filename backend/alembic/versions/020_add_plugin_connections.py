"""add encrypted external plugin connections

Revision ID: 020_add_plugin_connections
Revises: 019_add_document_and_investigation_models
"""
from alembic import op
import sqlalchemy as sa


revision = "020_add_plugin_connections"
down_revision = "019_add_document_and_investigation_models"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "plugin_connections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("plugin_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="connected"),
        sa.Column("auth_type", sa.String(32), nullable=False, server_default="oauth2"),
        sa.Column("account_label", sa.String(255), nullable=False, server_default="Connected"),
        sa.Column("credentials_encrypted", sa.Text(), nullable=False),
        sa.Column("scopes", sa.Text(), nullable=False, server_default=""),
        sa.Column("metadata_json", sa.JSON()),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "plugin_id", name="uq_plugin_connections_user_plugin"),
    )
    op.create_index("idx_plugin_connections_user_id", "plugin_connections", ["user_id"])


def downgrade():
    op.drop_index("idx_plugin_connections_user_id", table_name="plugin_connections")
    op.drop_table("plugin_connections")
