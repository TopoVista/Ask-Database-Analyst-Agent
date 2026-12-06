from __future__ import annotations

from uuid import UUID

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.session import QuerySession


class SessionAccessError(Exception):
    """The requested session belongs to a different user or connection."""


async def get_or_create_query_session(
    db: AsyncSession,
    *,
    session_id: UUID,
    user_id: UUID,
    connection_id: UUID,
    title: str,
) -> QuerySession:
    """Create a conversation once; the calling route controls its transaction."""
    session = await db.get(QuerySession, session_id)
    if session is None:
        # Two first messages can arrive concurrently with the same client UUID.
        # Keep the winner's ownership, connection and title; never overwrite it.
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        await db.execute(
            insert(QuerySession)
            .values(id=session_id, user_id=user_id, connection_id=connection_id, title=title)
            .on_conflict_do_nothing(index_elements=[QuerySession.id])
        )
        session = await db.get(QuerySession, session_id)
    if session is None or session.user_id != user_id or session.connection_id != connection_id:
        raise SessionAccessError
    return session
