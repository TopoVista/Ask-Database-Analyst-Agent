from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated


class SessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    connection_id: UUID
    project_id: UUID | None = None
    title: str | None = None
    created_at: datetime
    updated_at: datetime
    query_count: int | None = None


class ChatProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    connection_id: UUID
    name: str
    created_at: datetime


ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$")]


class ChatProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    connection_id: UUID
    name: ProjectName


class ProjectSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    title: ProjectName = "New chat"
