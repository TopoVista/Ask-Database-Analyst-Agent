# Private chat projects and bounded resume API

This is a first slice of durable conversation grouping, not a new analytical
workspace and not a claim of multi-source agent execution. MetricTrace's
existing Workspace/WorkspaceMember/MetricSource replay metadata stays
unchanged. A private ChatProject is only a real, persisted personal
conversation collection pinned to one existing owned database connection.

## API
- POST /api/v1/sessions/projects {id,connection_id,name} creates a collection
  for an active, authenticated owner's connection. Reuse the same client
  UUID and same fields for a safe retry; a conflicting binding is refused.
- GET /api/v1/sessions/projects and GET /api/v1/sessions/projects/{id}
  list/read only the owner's collections without credentials.
- POST /api/v1/sessions/projects/{id}/sessions {id,title} allocates a
  conversation pinned to the collection's stored database. This endpoint
  does not accept a connection or user override. A prior session UUID in
  another project or source is refused.
- GET /api/v1/sessions?project_id={id} filters the existing session list.
  The unfiltered legacy endpoint continues to include existing chats.
- GET /api/v1/sessions/{id}/resume?limit=50 returns a recent history page in
  chronological order with has_more, next_before (oldest visible row UUID),
  and can_continue. Request the next older page with before=next_before;
  cursor must belong to this user's same conversation. can_continue becomes
  false if the pinned source is no longer active or owned.
- Existing GET /api/v1/sessions/{id} shape stays available; both it and
  SessionMemory validate history-row ownership against the session to
  prevent a foreign row being returned or used as model context.

The existing SQL query path accepts the same session UUID and connection ID;
it validates the stored owner, active database and linked project before
execution. Project binding is immutable. Legacy sessions without a project
remain valid and unchanged. No raw source content is duplicated: project
storage contains ID, owner, pinned connection, name and timestamp only.

## Migration and limits
Migration 024 is additive: create chat_projects, add nullable project_id to
query_sessions, indexes/FKs. SQLite uses non-destructive ADD COLUMN to avoid
dropping the parent table and cascading legacy query history. PostgreSQL uses
native ADD COLUMN and foreign key. A downgrade would remove project
associations and is refused. Test both full Alembic upgrade and a fixture
where FK cascades are enabled. No deploy or production data accessed.

Existing source deletion behavior removes its sessions and associated
project metadata through the connection's cascade; this does not introduce
a new retention promise. Inactive sources remain readable but cannot resume
execution. Existing chat title/turn content remains in current query history.

This API is not yet wired to frontend controls. A product integration should
use the project endpoints in an explicit authenticated picker, call resume
on selection and clear prior visible/local messages when switching owner or
source. Do not automatically restore enabled plugins or provider consent.
The existing Drive-only path returns a connector-only SSE response and does
not persist these turns; this candidate does not alter that connector path.
Project source binding is one real database, not multi-database aggregation
or per-project Drive/Gmail permissions. Extending to multiple sources and
full Workspace selection requires coordinated changes in query routing,
connector consent, owner membership, replay workspace choice, and history
provenance. Do not advertise this as full ChatGPT-style project support yet.
