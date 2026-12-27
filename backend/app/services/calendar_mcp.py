"""Optional, bounded Google Calendar read via Workspace MCP. No write tools or fallback."""
from __future__ import annotations

import asyncio
import json
import re
from datetime import date as calendar_date, datetime
from typing import Any

import httpx

ENDPOINT = "https://calendarmcp.googleapis.com/mcp/v1self"
PROTOCOL = "2026-07-28"
MAX_BYTES = 256 * 1024
READ_SCOPES = {
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events.readonly",
}
_LIST_PROMPTS = {"list calendar events", "list my calendar events", "list my upcoming calendar events",
                 "show my calendar events", "show my upcoming calendar events", "list upcoming events"}

def verified_calendar_read(creds: dict[str, Any]) -> bool:
    scopes = creds.get("granted_scopes")
    return isinstance(scopes, list) and all(isinstance(s, str) for s in scopes) and bool(READ_SCOPES.intersection(scopes))

def list_args(params: dict[str, Any]) -> dict[str, Any]:
    # Exact list-only request; never silently drop an unknown keyword/time/calendar filter.
    if params.keys() - {"query", "max_results"}:
        raise ValueError("Calendar MCP currently supports only an unfiltered upcoming-events list.")
    query = params.get("query", "")
    if not isinstance(query, str) or (query and query.strip().lower().rstrip("?") not in _LIST_PROMPTS):
        raise ValueError("Use 'List my upcoming calendar events'; other Calendar MCP searches need separate support.")
    n = params.get("max_results", 6)
    if type(n) is not int or not 1 <= n <= 15:
        raise ValueError("Calendar MCP limit must be an integer from 1 to 15.")
    return {"calendarId": "primary", "pageSize": n, "orderBy": "startTime"}

def _decode(raw: bytes, mime: str) -> dict[str, Any]:
    try:
        text = raw.decode("utf-8")
        if mime == "application/json":
            envelope = json.loads(text)
        elif mime == "text/event-stream":
            frames = []
            for block in re.split(r"\r?\n\r?\n", text):
                parts = [line[5:].lstrip(" ") for line in block.splitlines() if line.startswith("data:")]
                if parts:
                    frames.append(json.loads("\n".join(parts)))
            if len(frames) != 1:
                raise ValueError()
            envelope = frames[0]
        else:
            raise ValueError()
        if not isinstance(envelope, dict) or envelope.get("jsonrpc") != "2.0" or type(envelope.get("id")) is not int or envelope["id"] != 1:
            raise ValueError()
    except (ValueError, UnicodeError, TypeError):
        raise ValueError("Calendar MCP response was malformed.") from None
    if "error" in envelope:
        err = envelope["error"]
        if isinstance(err, dict) and err.get("code") == -32021:
            raise PermissionError("Calendar MCP requires approval; this read-only client cannot complete the approval.")
        raise ValueError("Calendar MCP returned an error; check agent OAuth configuration and permissions.")
    result = envelope.get("result")
    if not isinstance(result, dict):
        raise ValueError("Calendar MCP response did not contain a result.")
    if result.get("resultType") == "input_required" or "inputRequests" in result or "requestState" in result:
        raise PermissionError("Calendar MCP requires human approval; no data was accepted.")
    if result.get("resultType") not in (None, "complete") or result.get("isError", False) is not False:
        raise ValueError("Calendar MCP result was not confirmed successful.")
    # Structured MCP output, or one JSON text block from legacy successful tool results.
    payload = result.get("structuredContent")
    if payload is None:
        content = result.get("content")
        if not isinstance(content, list) or len(content) != 1 or not isinstance(content[0], dict) or content[0].get("type") != "text":
            raise ValueError("Calendar MCP did not return structured event data.")
        try:
            payload = json.loads(content[0]["text"])
        except (KeyError, ValueError, TypeError):
            raise ValueError("Calendar MCP did not return structured event data.") from None
    if not isinstance(payload, dict):
        raise ValueError("Calendar MCP did not return structured event data.")
    return payload

def _items(payload: dict[str, Any], cap: int) -> list[dict[str, Any]]:
    # A summary or unknown shape does not prove that the calendar is empty.
    if "events" not in payload:
        raise ValueError("Calendar MCP response was missing event-list fields.")
    events = payload["events"]
    if not isinstance(events, list) or len(events) > cap:
        raise ValueError("Calendar MCP response exceeded the event count limit.")

    def bounded(value: Any, limit: int) -> str | None:
        return value[:limit] if isinstance(value, str) else None

    def event_time(event: dict[str, Any], key: str) -> tuple[str, calendar_date | datetime]:
        value = event.get(key)
        if not isinstance(value, dict):
            raise ValueError("Calendar MCP returned an event without a valid time.")
        raw_date, raw_timestamp = value.get("date"), value.get("dateTime")
        try:
            if isinstance(raw_date, str) and raw_timestamp is None and re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
                return raw_date, calendar_date.fromisoformat(raw_date)
            if (raw_date is None and isinstance(raw_timestamp, str) and len(raw_timestamp) <= 64
                    and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})", raw_timestamp)):
                parsed = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
                if parsed.tzinfo is not None:
                    return raw_timestamp, parsed
        except ValueError:
            pass
        raise ValueError("Calendar MCP returned an event without a valid time.")

    items = []
    for event in events:
        if (not isinstance(event, dict) or not isinstance(event.get("id"), str)
                or not event["id"].strip() or len(event["id"]) > 256):
            raise ValueError("Calendar MCP returned an invalid event.")
        if event.get("status") == "cancelled":
            continue
        start, parsed_start = event_time(event, "start")
        end, parsed_end = event_time(event, "end")
        if type(parsed_start) is not type(parsed_end) or parsed_end <= parsed_start:
            raise ValueError("Calendar MCP returned inconsistent event times.")
        # Never expose attendees, descriptions, joining codes, attachments or arbitrary links.
        items.append({"id": bounded(event["id"], 256), "summary": bounded(event.get("summary"), 240) or "(Untitled event)",
                      "start": start, "end": end, "link": None})
    return items

async def list_calendar_mcp(client: httpx.AsyncClient, token: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    args = list_args(params)
    if not isinstance(token, str) or not token:
        raise PermissionError("Calendar connection must be reauthorized.")
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
               "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": PROTOCOL,
               "Accept-Encoding": "identity"}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "list_events", "arguments": args, "_meta": {
                "io.modelcontextprotocol/protocolVersion": PROTOCOL,
                "io.modelcontextprotocol/clientInfo": {"name": "MetricTrace", "version": "1"},
                "io.modelcontextprotocol/clientCapabilities": {}
            }}}
    try:
        async with asyncio.timeout(15):
            async with client.stream("POST", ENDPOINT, headers=headers, json=body, follow_redirects=False, timeout=10) as response:
                if response.status_code != 200:
                    raise ValueError("Calendar MCP unavailable; verify enabled API, agent OAuth client and permissions.")
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise ValueError("Calendar MCP returned unsupported response encoding.")
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(raw) + len(chunk) > MAX_BYTES:
                        raise ValueError("Calendar MCP response exceeded the byte limit.")
                    raw.extend(chunk)
                mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    except (httpx.HTTPError, TimeoutError):
        raise ValueError("Calendar MCP request unavailable; no data was accepted.") from None
    return _items(_decode(bytes(raw), mime), args["pageSize"])
