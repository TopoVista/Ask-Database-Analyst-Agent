# Calendar Workspace MCP (opt-in, read-only pilot)

Default off. This draft does not activate the pilot, alter stored credentials, replace existing Google connections, or make any live provider requests.

The adapter supports the existing authenticated Calendar `list_events` action only. It uses the fixed official `https://calendarmcp.googleapis.com/mcp/v1self` endpoint, protocol `2026-07-28`, one primary-calendar request and at most 15 records (5 in chat). The provider's default upcoming seven-day window applies; it does not guarantee exhaustive scheduling information. It rejects keyword, explicit date, other calendar, and pagination filters instead of silently widening scope. In chat, opt into Calendar and ask exactly “List my upcoming calendar events”. Only event ID, summary (bounded), start/end are retained; descriptions, attendees, links, and conferencing details are omitted. The response is not an instruction.

No interactive approval is fabricated: self-mode returns only data permitted without interactive approval and can still reject user-review-required actions. Any error or elicitation stops the read; no retry with REST, no input-response or write tool. Unknown response shapes fail closed. The transport accepts bounded JSON and SSE responses, uses a 15s overall time cap, a 256 KiB body cap, no redirects, and no provider error body exposure. It is not a general-purpose MCP client.

Owner/admin setup before turning on `GOOGLE_CALENDAR_MCP_ENABLED=true`:
- Verify Google Cloud project's Calendar API and Calendar MCP API (`calendarmcp.googleapis.com`) are enabled on Standard/non-paid tier.
- Verify the existing Google OAuth client is marked **Use this client for an AI-powered agent**. No new Calendar OAuth redirect is introduced; continue using the registered existing MetricTrace callback.
- Calendar read-only scope is sufficient: `https://www.googleapis.com/auth/calendar.events.readonly` or the existing `https://www.googleapis.com/auth/calendar.readonly`. Do not request write scopes.
- The connection needs an actual scope grant receipt from Google's callback or refresh, not the requested-scope catalog. Legacy Calendar connections might need reauthorization; do not overwrite existing connection without approval.
- Validate in a disposable synthetic account/calendar only; then review activation separately. Keep this mode disabled if provider consent or user-review prerequisites are unavailable.

The other Google connectors still use their prior REST paths. Google announced external AI agents must adopt Workspace MCP or gwscli from February 1, 2027; this pilot is only the Calendar slice and does not make the other paths compliant. Reserve full `/mcp/v1` for a later human approval UI implementing provider request binding and trusted decision callbacks, not tool-controlled approval.

Official references:
- [Calendar list_events schema](https://developers.google.com/workspace/calendar/api/v3/reference/mcp/tools_list/list_events)
- [Calendar MCP setup](https://developers.google.com/workspace/calendar/api/guides/configure-mcp-server)
- [Self-mode and approval protocol](https://developers.google.com/workspace/guides/mcp-elicitation)
- [Workspace release notes](https://developers.google.com/workspace/release-notes)
