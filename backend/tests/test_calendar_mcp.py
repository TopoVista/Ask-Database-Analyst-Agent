"""Synthetic MCP contracts only: no provider accounts, network, or credentials."""
import json

import httpx
import pytest

from app.services.calendar_mcp import (
    ENDPOINT, MAX_BYTES, _decode, _items, list_args, list_calendar_mcp, verified_calendar_read,
)


def success(events):
    return {"jsonrpc": "2.0", "id": 1, "result": {"resultType": "complete",
            "structuredContent": {"events": events}}}


@pytest.mark.asyncio
async def test_calendar_list_contract_and_private_field_exclusion():
    calls = []
    async def mock(request):
        calls.append(request)
        body = json.loads(request.content)
        assert str(request.url) == ENDPOINT
        assert request.method == "POST"
        assert request.headers["MCP-Protocol-Version"] == "2026-07-28"
        assert body["method"] == "tools/call"
        assert body["params"]["name"] == "list_events"
        assert body["params"]["arguments"] == {
            "calendarId": "primary", "pageSize": 5, "orderBy": "startTime"}
        assert body["params"]["_meta"]["io.modelcontextprotocol/clientCapabilities"] == {}
        return httpx.Response(200, json=success([
            {"id": "qa", "summary": "Synthetic meeting", "description": "excluded",
             "attendees": [{"email": "excluded@example.invalid"}],
             "conferenceData": {"codes": ["excluded"]},
             "start": {"date": "2026-12-27"}, "end": {"date": "2026-12-28"}}]))
    async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
        result = await list_calendar_mcp(client, "synthetic-token",
            {"query": "List my upcoming calendar events", "max_results": 5})
    assert len(calls)==1
    assert result == [{"id": "qa", "summary": "Synthetic meeting", "start": "2026-12-27",
                      "end": "2026-12-28", "link": None}]


@pytest.mark.parametrize("params", [
    {"query": "Find customer meetings"}, {"query": "List calendar events and send to another person"},
    {"max_results": True}, {"max_results": 16}, {"max_results": 0}, {"max_results": "5"},
    {"calendarId": "another"}, {"time_min": "2026-12-27"}, {"pageToken": "next"},
])
def test_reject_unsupported_requests(params):
    with pytest.raises(ValueError):
        list_args(params)


@pytest.mark.parametrize("envelope", [
    {"jsonrpc": "2.0", "id": 1, "error": {"code": -32021}},
    {"jsonrpc": "2.0", "id": 1, "result": {"resultType": "input_required", "requestState": "opaque"}},
    {"jsonrpc": "2.0", "id": 8, "result": {}},
    {"jsonrpc": "2.0", "id": 1, "result": {"isError": True}},
    {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type":"text","text":"unstructured"}]}},
])
def test_fail_closed_malformed_or_approval(envelope):
    with pytest.raises((ValueError, PermissionError)):
        _decode(json.dumps(envelope).encode(), "application/json")


def test_sse_and_empty_result():
    envelope = {"jsonrpc":"2.0","id":1,"result":{"resultType":"complete","isError":False,
                "content":[{"type":"text","text":'{"events":[]}'}]}}
    assert _items(_decode(("data: "+json.dumps(envelope)+"\n\n").encode(),"text/event-stream"), 5)==[]
    with pytest.raises(ValueError):
        _items({"events":[{}]*6},5)
    with pytest.raises(ValueError):
        _items({},5)


@pytest.mark.parametrize("fixture", [
    {"status":302, "headers":{"Location":"https://invalid.example/"}},
    {"status":401},
    {"status":200,"content":b"x"*(MAX_BYTES+1),"headers":{"content-type":"application/json"}},
])
@pytest.mark.asyncio
async def test_http_failure_caps_no_retry(fixture):
    calls=[]
    async def mock(request):
        calls.append(str(request.url))
        return httpx.Response(fixture["status"], content=fixture.get("content", b""),
                              headers=fixture.get("headers", {}))
    async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
        with pytest.raises(ValueError):
            await list_calendar_mcp(client,"synthetic-token",{})
    assert calls==[ENDPOINT]


def test_verified_grant_receipt_required():
    assert not verified_calendar_read({})
    assert not verified_calendar_read({"granted_scopes":"https://www.googleapis.com/auth/calendar.readonly"})
    assert not verified_calendar_read({"granted_scopes":["https://www.googleapis.com/auth/drive.readonly"]})
    assert verified_calendar_read({"granted_scopes":["https://www.googleapis.com/auth/calendar.events.readonly"]})


@pytest.mark.parametrize("payload", [
    {"summary": "No evidence of a complete result"},
    {"events": None},
    {"events": [{"id": "", "start": {"date": "2026-12-27"}, "end": {"date": "2026-12-28"}}]},
    {"events": [{"id": "x"*257, "start": {"date": "2026-12-27"}, "end": {"date": "2026-12-28"}}]},
    {"events": [{"id": "x", "start": {"date": "2026-02-31"}, "end": {"date": "2026-03-01"}}]},
    {"events": [{"id": "x", "start": {"dateTime": "2026-12-27T10:00:00"}, "end": {"dateTime": "2026-12-27T11:00:00Z"}}]},
    {"events": [{"id": "x", "start": {"dateTime": "2026-12-27T10:00:00Z"}, "end": {"date": "2026-12-28"}}]},
    {"events": [{"id": "x", "start": {"dateTime": "2026-12-27T10:00:00Z"}, "end": {"dateTime": "2026-12-27T09:00:00Z"}}]},
    {"events": [{"id": "x", "start": {"date": "2026-12-27", "dateTime": "2026-12-27T10:00:00Z"}, "end": {"date": "2026-12-28"}}]},
])
def test_calendar_rejects_ambiguous_or_invalid_event_evidence(payload):
    with pytest.raises(ValueError):
        _items(payload, 5)


def test_calendar_accepts_offset_aware_timestamps():
    event = {"id": "qa", "summary": "Synthetic", "start": {"dateTime": "2026-12-27T09:00:00+05:30"},
             "end": {"dateTime": "2026-12-27T04:00:00Z"}}
    assert _items({"events": [event]}, 5)[0]["start"] == "2026-12-27T09:00:00+05:30"
