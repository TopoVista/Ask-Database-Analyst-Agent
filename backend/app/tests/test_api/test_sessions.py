from __future__ import annotations

from uuid import uuid4

import pytest

from app.models.connection import DBConnection
from app.models.database import get_sessionmaker
from app.models.user import User
from app.services.query_session_service import SessionAccessError, get_or_create_query_session


@pytest.mark.asyncio
async def test_session_reuse_and_history_lookup_preserve_scope(client):
    session_id = uuid4()
    async with get_sessionmaker()() as db:
        owner = User(clerk_id="dev-user", email="dev@example.com")
        other = User(clerk_id="other-user", email="other@example.com")
        db.add_all([owner, other])
        await db.flush()

        def connection(user, name):
            return DBConnection(
                user_id=user.id, name=name, host="db.example.test",
                database_name="metrics", username="reader", password_encrypted="local-fixture",
            )

        primary, alternate, foreign = (
            connection(owner, "primary"),
            connection(owner, "alternate"),
            connection(other, "foreign"),
        )
        db.add_all([primary, alternate, foreign])
        await db.flush()
        await get_or_create_query_session(
            db, session_id=session_id, user_id=owner.id, connection_id=primary.id, title="First",
        )
        await db.commit()
        again = await get_or_create_query_session(
            db, session_id=session_id, user_id=owner.id, connection_id=primary.id, title="Repeat",
        )
        assert again.title == "First"

        for user, candidate in [(owner, alternate), (other, foreign)]:
            with pytest.raises(SessionAccessError):
                await get_or_create_query_session(
                    db, session_id=session_id, user_id=user.id, connection_id=candidate.id, title="No",
                )

        foreign_id = uuid4()
        await get_or_create_query_session(
            db, session_id=foreign_id, user_id=other.id, connection_id=foreign.id, title="Foreign",
        )
        await db.commit()

    existing = await client.get(f"/api/v1/sessions/{session_id}")
    assert existing.status_code == 200
    assert existing.json()["session"]["title"] == "First"
    assert existing.json()["history"] == []
    assert (await client.get(f"/api/v1/sessions/{foreign_id}")).status_code == 404
    assert (await client.get(f"/api/v1/sessions/{uuid4()}")).status_code == 404
    assert (await client.get("/api/v1/sessions/not-a-uuid")).status_code == 422
