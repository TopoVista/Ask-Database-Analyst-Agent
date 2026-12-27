from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, or_, select

from app.dependencies import get_current_user, get_db
from app.models.connection import DBConnection
from app.models.query_history import QueryHistory
from app.models.session import ChatProject, QuerySession
from app.schemas.auth import AuthenticatedUser
from app.schemas.session import ChatProjectCreate, ChatProjectRead, ProjectSessionCreate, SessionRead
from app.services.query_session_service import (
    SessionAccessError, SessionConflictError, create_chat_project, get_chat_project, get_or_create_query_session,
)
from app.services.user_service import ensure_user

router = APIRouter(prefix="/sessions", tags=["sessions"])


async def _owned_session(db, session_id, user_id):
    session = await db.get(QuerySession, session_id)
    if session is None or session.user_id != user_id:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.project_id is not None:
        try:
            project = await get_chat_project(db, user_id, session.project_id)
            if project.connection_id != session.connection_id:
                raise SessionAccessError
        except SessionAccessError:
            raise HTTPException(status_code=404, detail="Session not found") from None
    return session


@router.get("", response_model=list[SessionRead])
async def list_sessions(
    project_id: UUID | None = None,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    user = await ensure_user(db, current_user)
    if project_id is not None:
        try:
            await get_chat_project(db, user.id, project_id)
        except SessionAccessError:
            raise HTTPException(status_code=404, detail="Project not found") from None
    query = (
        select(QuerySession, func.count(QueryHistory.id).label("query_count"))
        .outerjoin(QueryHistory, and_(QueryHistory.session_id == QuerySession.id, QueryHistory.user_id == user.id))
        .outerjoin(ChatProject, ChatProject.id == QuerySession.project_id)
        .where(QuerySession.user_id == user.id)
        .where(or_(QuerySession.project_id.is_(None),
                   and_(ChatProject.user_id == user.id, ChatProject.connection_id == QuerySession.connection_id)))
        .group_by(QuerySession.id)
        .order_by(QuerySession.created_at.desc(), QuerySession.id.desc())
    )
    if project_id is not None:
        query = query.where(QuerySession.project_id == project_id)
    sessions = []
    for session, query_count in (await db.execute(query)).all():
        data = SessionRead.model_validate(session)
        sessions.append(data.model_copy(update={"query_count": int(query_count or 0)}))
    return sessions


# Static project routes must be registered before the legacy UUID route.
@router.get("/projects", response_model=list[ChatProjectRead])
async def list_projects(current_user: AuthenticatedUser = Depends(get_current_user), db=Depends(get_db)):
    user = await ensure_user(db, current_user)
    result = await db.execute(select(ChatProject).join(DBConnection, DBConnection.id == ChatProject.connection_id)
        .where(ChatProject.user_id == user.id, DBConnection.user_id == user.id)
        .order_by(ChatProject.created_at.desc(), ChatProject.id.desc()))
    return result.scalars().all()


@router.post("/projects", response_model=ChatProjectRead)
async def new_project(payload: ChatProjectCreate, current_user: AuthenticatedUser = Depends(get_current_user), db=Depends(get_db)):
    user = await ensure_user(db, current_user)
    try:
        return await create_chat_project(db, project_id=payload.id, user_id=user.id,
                                         connection_id=payload.connection_id, name=payload.name)
    except SessionAccessError:
        raise HTTPException(status_code=404, detail="Project or source not found") from None
    except SessionConflictError:
        raise HTTPException(status_code=409, detail="Project ID already in use") from None


@router.get("/projects/{project_id}", response_model=ChatProjectRead)
async def read_project(project_id: UUID, current_user: AuthenticatedUser = Depends(get_current_user), db=Depends(get_db)):
    user = await ensure_user(db, current_user)
    try:
        return await get_chat_project(db, user.id, project_id)
    except SessionAccessError:
        raise HTTPException(status_code=404, detail="Project not found") from None


@router.post("/projects/{project_id}/sessions", response_model=SessionRead)
async def new_project_session(project_id: UUID, payload: ProjectSessionCreate, current_user: AuthenticatedUser = Depends(get_current_user), db=Depends(get_db)):
    user = await ensure_user(db, current_user)
    try:
        project = await get_chat_project(db, user.id, project_id, active=True)
        return await get_or_create_query_session(db, session_id=payload.id, user_id=user.id,
            connection_id=project.connection_id, project_id=project_id, title=payload.title)
    except SessionAccessError:
        raise HTTPException(status_code=404, detail="Project, source or session not found") from None


@router.get("/{session_id}")
async def get_session(session_id: UUID, current_user: AuthenticatedUser = Depends(get_current_user), db=Depends(get_db)):
    """Legacy session/history shape; filter history by authenticated owner."""
    user = await ensure_user(db, current_user)
    session = await _owned_session(db, session_id, user.id)
    result = await db.execute(select(QueryHistory).where(QueryHistory.session_id == session.id,
        QueryHistory.user_id == user.id).order_by(QueryHistory.created_at.asc(), QueryHistory.id.asc()))
    return {"session": session, "history": result.scalars().all()}


@router.get("/{session_id}/resume")
async def resume_session(
    session_id: UUID,
    before: UUID | None = None,
    limit: int = Query(50, ge=1, le=100),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Bounded history page; cursor cannot refer to a different owner/session."""
    user = await ensure_user(db, current_user)
    session = await _owned_session(db, session_id, user.id)
    query = select(QueryHistory).where(QueryHistory.session_id == session.id, QueryHistory.user_id == user.id)
    if before is not None:
        cursor = (await db.execute(select(QueryHistory).where(QueryHistory.id == before,
            QueryHistory.session_id == session.id, QueryHistory.user_id == user.id))).scalar_one_or_none()
        if cursor is None:
            raise HTTPException(status_code=404, detail="History cursor not found")
        query = query.where(or_(QueryHistory.created_at < cursor.created_at,
            and_(QueryHistory.created_at == cursor.created_at, QueryHistory.id < cursor.id)))
    rows = list((await db.execute(query.order_by(QueryHistory.created_at.desc(), QueryHistory.id.desc()).limit(limit+1))).scalars())
    has_more = len(rows) > limit
    rows = rows[:limit]
    source_active = (await db.execute(select(DBConnection.id).where(DBConnection.id == session.connection_id,
        DBConnection.user_id == user.id, DBConnection.is_active.is_(True)))).scalar_one_or_none() is not None
    return {"session": session, "history": list(reversed(rows)), "has_more": has_more,
            "next_before": str(rows[-1].id) if has_more else None, "can_continue": source_active}
