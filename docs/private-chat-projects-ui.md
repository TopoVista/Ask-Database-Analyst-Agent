# Projects & history UI (D2 first-slice)

The existing History navigation now hosts real private projects and saved
database chat sessions. Project creation uses a real owned active database,
not a sample or inferred analytics workspace. New project chats are
allocated by the server before opening the dashboard, then resumed using the
same persistent session and pinned DB. Existing saved chats remain visible
through All saved chats. Older turns load only on explicit request,
50 rows/page, owner/session/cursor scoped on the server.

Client transcript conversion checks server-returned owner/session/source/
project identities, excludes mismatched history rows, does not expose raw
backend errors and uses literal text. Owner-scoped query keys and in-memory
state are cleared on authentication change. A project or resumed legacy chat
pins its DB in the header; changing or automatically falling back to another
DB is prevented until a new standalone investigation is chosen. Unavailable
sources remain inspectable as saved history but cannot be resumed for work.
Plugin flags and prior visible messages are cleared on session switch.

This is deliberately NOT a multi-source project workspace. Only normal saved
database turns are resumed; connector/document-only history and per-project
provider approvals remain outside this slice. Reloading does not restore an
unverified client transcript; use Projects & history to reopen server state.
No ChatInterface, query-streaming or PDF hooks modified by this lane; the
coordinator must maintain owner/source guard and cancellation of stale runs
there. No real provider calls or production data used in UI tests.
