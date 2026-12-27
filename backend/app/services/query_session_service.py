from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.connection import DBConnection
from app.models.session import ChatProject, QuerySession


class SessionAccessError(Exception):
    """The requested project/session/source does not belong to the user."""


class SessionConflictError(Exception):
    """The project ID already refers to different metadata."""


async def _connection_owned(db: AsyncSession, user_id: UUID, connection_id: UUID, *, active: bool) -> bool:
    query = select(DBConnection.id).where(DBConnection.id == connection_id, DBConnection.user_id == user_id)
    if active:
        query = query.where(DBConnection.is_active.is_(True))
    return (await db.execute(query)).scalar_one_or_none() is not None


async def get_chat_project(db: AsyncSession, user_id: UUID, project_id: UUID, *, active: bool = False) -> ChatProject:
    project = await db.get(ChatProject, project_id)
    if project is None or project.user_id != user_id or not await _connection_owned(
        db, user_id, project.connection_id, active=active
    ):
        raise SessionAccessError
    return project


async def create_chat_project(
    db: AsyncSession, *, project_id: UUID, user_id: UUID, connection_id: UUID, name: str
) -> ChatProject:
    """Retry-safe immutable source binding; never accept a foreign DB connection."""
    if not await _connection_owned(db, user_id, connection_id, active=True):
        raise SessionAccessError
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    await db.execute(
        insert(ChatProject).values(id=project_id, user_id=user_id, connection_id=connection_id, name=name)
        .on_conflict_do_nothing(index_elements=[ChatProject.id])
    )
    project = await get_chat_project(db, user_id, project_id, active=True)
    if project.connection_id != connection_id or project.name != name:
        raise SessionConflictError
    return project


async def get_or_create_query_session(
    db: AsyncSession,
    *,
    session_id: UUID,
    user_id: UUID,
    connection_id: UUID,
    title: str,
    project_id: UUID | None = None,
) -> QuerySession:
    """Create once, validate source and project on every execution/reuse."""
    if not await _connection_owned(db, user_id, connection_id, active=True):
        raise SessionAccessError
    if project_id is not None:
        project = await get_chat_project(db, user_id, project_id, active=True)
        if project.connection_id != connection_id:
            raise SessionAccessError
    session = await db.get(QuerySession, session_id)
    if session is None:
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        await db.execute(
            insert(QuerySession)
            .values(id=session_id, user_id=user_id, connection_id=connection_id, title=title, project_id=project_id)
            .on_conflict_do_nothing(index_elements=[QuerySession.id])
        )
        session = await db.get(QuerySession, session_id)
    if session is None or session.user_id != user_id or session.connection_id != connection_id:
        raise SessionAccessError
    if project_id is not None and session.project_id != project_id:
        raise SessionAccessError
    # Legacy query endpoint intentionally omits project_id. A linked session
    # still enforces the stored owner/source association on every execution.
    if session.project_id is not None:
        project = await get_chat_project(db, user_id, session.project_id, active=True)
        if project.connection_id != connection_id:
            raise SessionAccessError
    return session


async def existing_session_for_source_boundary(db: AsyncSession, user_id: UUID, session_id: str | None) -> QuerySession | None:
    """Check a supplied existing session before connector or attachment access."""
    if not session_id:
        return None
    try:
        key = UUID(str(session_id))
    except ValueError:
        raise SessionAccessError from None
    session = await db.get(QuerySession, key)
    if session is not None and session.user_id != user_id:
        raise SessionAccessError
    if session is not None and session.project_id is not None:
        project = await get_chat_project(db, user_id, session.project_id, active=True)
        if project.connection_id != session.connection_id:
            raise SessionAccessError
    return session
