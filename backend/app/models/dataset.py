from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, LargeBinary, String, Text, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.database import Base


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="file")
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    database_backed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    descriptor_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DatasetArtifact(Base):
    """A bounded normalized SQLite artifact, not loaded by metadata queries."""
    __tablename__ = "dataset_artifacts"
    __table_args__ = (
        CheckConstraint("size_bytes > 0 AND size_bytes <= 1048576", name="ck_dataset_artifact_size"),
        CheckConstraint("length(payload) = size_bytes", name="ck_dataset_artifact_payload_size"),
    )
    dataset_id: Mapped[str] = mapped_column(String(36), ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class DatasetArtifactGuard(Base):
    """Singleton used to serialize quota checks and artifact mutations."""
    __tablename__ = "dataset_artifact_guard"
    __table_args__ = (CheckConstraint("id = 1", name="ck_dataset_artifact_guard_singleton"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
