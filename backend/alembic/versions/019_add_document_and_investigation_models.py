"""add structured document intelligence and investigation persistence models

Revision ID: 019_add_document_and_investigation_models
Revises: 018_add_metric_observation_schedules
"""
from alembic import op
import sqlalchemy as sa


revision = "019_add_document_and_investigation_models"
down_revision = "018_add_metric_observation_schedules"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.String(512), nullable=False),
        sa.Column("file_type", sa.String(32), nullable=False),
        sa.Column("mime_type", sa.String(128), nullable=False, server_default="application/octet-stream"),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("document_kind", sa.String(64), nullable=False, server_default="general_business"),
        sa.Column("extraction_status", sa.String(48), nullable=False, server_default="text_based"),
        sa.Column("readiness_status", sa.String(48), nullable=False, server_default="ready"),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("business_context_json", sa.JSON(), nullable=False),
        sa.Column("sections_json", sa.JSON(), nullable=False),
        sa.Column("tables_json", sa.JSON(), nullable=False),
        sa.Column("recommended_capabilities", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_documents_workspace_id", "documents", ["workspace_id"])
    op.create_index("ix_documents_content_hash", "documents", ["content_hash"])
    op.create_index("idx_documents_workspace_created", "documents", ["workspace_id", "created_at"])

    op.create_table(
        "document_pages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("extracted_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("extraction_method", sa.String(48), nullable=False, server_default="pypdf_text"),
        sa.Column("is_likely_scanned", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("has_table_like_text", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_document_pages_document_id", "document_pages", ["document_id"])

    op.create_table(
        "document_evidence",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("section_id", sa.String(128)),
        sa.Column("evidence_type", sa.String(48), nullable=False, server_default="reported_claim"),
        sa.Column("extraction_method", sa.String(48), nullable=False, server_default="deterministic_regex"),
        sa.Column("extracted_text", sa.Text(), nullable=False),
        sa.Column("numerical_value", sa.String(128)),
        sa.Column("unit", sa.String(64)),
        sa.Column("validation_status", sa.String(48), nullable=False, server_default="unverified_document_claim"),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_document_evidence_document_id", "document_evidence", ["document_id"])
    op.create_index("ix_document_evidence_workspace_id", "document_evidence", ["workspace_id"])

    op.create_table(
        "investigations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("operating_mode", sa.String(32), nullable=False, server_default="document_only"),
        sa.Column("interaction_mode", sa.String(16), nullable=False, server_default="auto"),
        sa.Column("status", sa.String(32), nullable=False, server_default="planned"),
        sa.Column("connection_id", sa.Uuid()),
        sa.Column("document_ids_json", sa.JSON(), nullable=False),
        sa.Column("dataset_ids_json", sa.JSON(), nullable=False),
        sa.Column("context_json", sa.JSON(), nullable=False),
        sa.Column("plan_json", sa.JSON(), nullable=False),
        sa.Column("hypotheses_json", sa.JSON(), nullable=False),
        sa.Column("claims_json", sa.JSON(), nullable=False),
        sa.Column("insights_json", sa.JSON(), nullable=False),
        sa.Column("artifacts_json", sa.JSON(), nullable=False),
        sa.Column("report_json", sa.JSON()),
        sa.Column("resource_usage_json", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_investigations_workspace_id", "investigations", ["workspace_id"])
    op.create_index("idx_investigations_workspace_created", "investigations", ["workspace_id", "created_at"])

    op.create_table(
        "investigation_tasks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("investigation_id", sa.Uuid(), nullable=False),
        sa.Column("task_key", sa.String(64), nullable=False),
        sa.Column("capability_id", sa.String(64), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("depends_on_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("inputs_json", sa.JSON(), nullable=False),
        sa.Column("output_json", sa.JSON()),
        sa.Column("evidence_refs_json", sa.JSON(), nullable=False),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["investigation_id"], ["investigations.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_investigation_tasks_investigation_id", "investigation_tasks", ["investigation_id"])


def downgrade():
    op.drop_index("ix_investigation_tasks_investigation_id", table_name="investigation_tasks")
    op.drop_table("investigation_tasks")
    op.drop_index("idx_investigations_workspace_created", table_name="investigations")
    op.drop_index("ix_investigations_workspace_id", table_name="investigations")
    op.drop_table("investigations")
    op.drop_index("ix_document_evidence_workspace_id", table_name="document_evidence")
    op.drop_index("ix_document_evidence_document_id", table_name="document_evidence")
    op.drop_table("document_evidence")
    op.drop_index("ix_document_pages_document_id", table_name="document_pages")
    op.drop_table("document_pages")
    op.drop_index("idx_documents_workspace_created", table_name="documents")
    op.drop_index("ix_documents_content_hash", table_name="documents")
    op.drop_index("ix_documents_workspace_id", table_name="documents")
    op.drop_table("documents")
