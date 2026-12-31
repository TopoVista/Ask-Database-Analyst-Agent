"""Dormant provenance for explicitly authored definitions; legacy rows remain unchanged."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, JSON, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.database import Base


class AuthoredMetricDefinition(Base):
    """Immutable authoring evidence, not evidence that the metric has been executed."""

    __tablename__ = "authored_metric_definitions"
    __table_args__ = (
        UniqueConstraint("workspace_id", "request_id", name="uq_authored_definition_request"),
    )
    definition_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("metric_definitions.id", ondelete="RESTRICT"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("metric_sources.id", ondelete="RESTRICT"), nullable=False
    )
    reference_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    reference_content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid(), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    template_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    scope: Mapped[dict] = mapped_column(JSON, nullable=False)
    template: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
