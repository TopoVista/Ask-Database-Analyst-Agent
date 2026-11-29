"""Persistent models for structured document intelligence and investigations."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Document(Base):
    """Workspace-scoped ingested document or uploaded context artifact."""

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    file_type: Mapped[str] = mapped_column(String(32), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False, default="application/octet-stream")
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    document_kind: Mapped[str] = mapped_column(String(64), nullable=False, default="general_business")
    extraction_status: Mapped[str] = mapped_column(String(48), nullable=False, default="text_based")
    readiness_status: Mapped[str] = mapped_column(String(48), nullable=False, default="ready")
    warnings_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    business_context_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    sections_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    tables_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    recommended_capabilities: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class DocumentPage(Base):
    """Page-level extracted text and parsing diagnostics for a Document."""

    __tablename__ = "document_pages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    extraction_method: Mapped[str] = mapped_column(String(48), nullable=False, default="pypdf_text")
    is_likely_scanned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_table_like_text: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    warnings_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class DocumentEvidence(Base):
    """Indexed, page-cited evidence item extracted from a Document."""

    __tablename__ = "document_evidence"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    section_id: Mapped[str | None] = mapped_column(String(128))
    evidence_type: Mapped[str] = mapped_column(String(48), nullable=False, default="reported_claim")
    extraction_method: Mapped[str] = mapped_column(String(48), nullable=False, default="deterministic_regex")
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False)
    numerical_value: Mapped[str | None] = mapped_column(String(128))
    unit: Mapped[str | None] = mapped_column(String(64))
    validation_status: Mapped[str] = mapped_column(
        String(48), nullable=False, default="unverified_document_claim"
    )
    warnings_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class Investigation(Base):
    """Persisted multi-stage business investigation with plan, claims, and report."""

    __tablename__ = "investigations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    operating_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="document_only")
    interaction_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="auto")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="planned")
    connection_id: Mapped[uuid.UUID | None] = mapped_column(Uuid())
    document_ids_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    dataset_ids_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    context_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    plan_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    hypotheses_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    claims_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    insights_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    artifacts_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    report_json: Mapped[dict | None] = mapped_column(JSON)
    resource_usage_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InvestigationTask(Base):
    """Persisted DAG task node belonging to an Investigation."""

    __tablename__ = "investigation_tasks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    task_key: Mapped[str] = mapped_column(String(64), nullable=False)
    capability_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    depends_on_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    inputs_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_json: Mapped[dict | None] = mapped_column(JSON)
    evidence_refs_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    warnings_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index("idx_documents_workspace_created", Document.workspace_id, Document.created_at)
Index("idx_investigations_workspace_created", Investigation.workspace_id, Investigation.created_at)
