"""Real helper execution with local httpx mock transport; no provider requests."""
import httpx
import pytest
from unittest.mock import AsyncMock
from uuid import uuid4
from app.services.google_connector_bounds import (
    bounded_sheet_range, bounded_metadata_params, read_sheets_preview,
    search_google_metadata, preflight_google_preview, MAX_VALUES_BYTES,
)


@pytest.mark.parametrize("name",["A:Z","1:50","A1:Z","A1:Z51","A1:AA50","Z2:A1","Sheet1","Sheet1!A1:A999","A0:B1","A1:B10000001","A1:B1?x=1","'Name'!A1:Z51"])
def test_invalid_range_rejected_before_provider(name):
    with pytest.raises(ValueError):
        bounded_sheet_range({"spreadsheet_id":"synthetic-sheet","range":name})


def test_explicit_native_range_dimensions_and_identifier():
    assert bounded_sheet_range({"spreadsheet_id":"abc_123","range":"'Quarter 4'!A10:Z59"})==("abc_123","'Quarter 4'!A10:Z59",50,26)
    assert bounded_sheet_range({"spreadsheet_id":"abc","range":"A1"})[-2:]==(1,1)
    with pytest.raises(ValueError): bounded_sheet_range({"spreadsheet_id":"../x","range":"A1"})
    with pytest.raises(ValueError): bounded_sheet_range({"spreadsheet_id":"abc"})
    with pytest.raises(ValueError): preflight_google_preview("gdrive","download_file",{})


@pytest.mark.asyncio
async def test_provider_request_is_encoded_and_only_requested_rectangle_returned():
    seen=[]
    async def handler(request):
        seen.append(request)
        return httpx.Response(200,json={"values":[["paid",1],["refunded",2]],"unused":"not forwarded"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result=await read_sheets_preview(client,"synthetic-token",{"spreadsheet_id":"abc","range":"'Quarter 4'!A10:B11"})
    assert len(seen)==1
    assert b"%27Quarter%204%27%21A10%3AB11" in seen[0].url.raw_path
    assert seen[0].headers["Accept-Encoding"]=="identity"
    assert result["data"]=={"values":[["paid",1],["refunded",2]],"range":"'Quarter 4'!A10:B11","scope":"bounded_preview_not_historical_snapshot"}
    assert "unused" not in str(result)


@pytest.mark.asyncio
async def test_reject_oversized_or_compressed_or_out_of_range_response():
    class ChunkStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"x" * (MAX_VALUES_BYTES//2)
            yield b"x" * (MAX_VALUES_BYTES//2+1)
    responses=[
        lambda:httpx.Response(200,content=b"x",headers={"Content-Length":str(MAX_VALUES_BYTES+1)}),
        lambda:httpx.Response(200,stream=ChunkStream()),
        lambda:httpx.Response(200,content=b"x",headers={"Content-Encoding":"synthetic"}),
        lambda:httpx.Response(200,json={"values":[[1,2,3]]}),
        lambda:httpx.Response(200,json={"values":[[1],[2],[3]]}),
    ]
    for response in responses:
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:response())) as client:
            with pytest.raises(ValueError):
                await read_sheets_preview(client,"synthetic-token",{"spreadsheet_id":"abc","range":"A1:B2"})


@pytest.mark.asyncio
async def test_metadata_search_uses_query_and_excludes_content():
    seen=[]
    async def handler(request):
        seen.append(request)
        return httpx.Response(200,json={"files":[{"id":"f1","name":"Quarterly","mimeType":"text/csv","content":"SHOULD NOT FORWARD"}]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result=await search_google_metadata(client,"synthetic",{"query":"Q4's ledger","max_results":2},sheets=True)
    assert "name contains 'Q4\\'s ledger'" in seen[0].url.params["q"]
    assert "spreadsheet" in seen[0].url.params["q"]
    assert seen[0].url.params["pageSize"]=="2"
    assert result["items"]==[{"id":"f1","name":"Quarterly"}]
    assert "content not fetched" in result["summary"]
    with pytest.raises(ValueError): bounded_metadata_params({"max_results":0},sheets=True)
    with pytest.raises(ValueError): bounded_metadata_params({"max_results":16},sheets=False)


@pytest.mark.asyncio
async def test_actual_plugin_service_preflight_precedes_connection_and_oauth_refresh():
    from app.services.plugin_service import PluginService
    service=PluginService.__new__(PluginService)
    service._get_connection=AsyncMock(side_effect=AssertionError("invalid request must not inspect connection"))
    service._ensure_fresh_google_token=AsyncMock(side_effect=AssertionError("invalid request must not refresh OAuth"))
    with pytest.raises(ValueError): await service.execute_action(uuid4(),"gsheets","read_sheet",{"spreadsheet_id":"abc","range":"A:Z"})
    with pytest.raises(ValueError): await service.execute_action(uuid4(),"gdrive","download_file",{"id":"x"})
    service._get_connection.assert_not_awaited()
    service._ensure_fresh_google_token.assert_not_awaited()

@pytest.mark.asyncio
@pytest.mark.parametrize("raw", [b'{"values":[[1e999]]}', b'{"values":[[-1e999]]}', b'{"values":'+b'['*10000+b']'*10000+b'}'])
async def test_malformed_numeric_or_nested_json_fails_closed(raw):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,content=raw))) as client:
        with pytest.raises(ValueError, match="valid JSON"):
            await read_sheets_preview(client,"synthetic-token",{"spreadsheet_id":"abc","range":"A1:B2"})

@pytest.mark.asyncio
@pytest.mark.parametrize("action,raw",[
    ("sheets",b'{"values":[["\ud800"]]}'),
    ("sheets",b'{"values":[["\udc00"]]}'),
    ("drive",b'{"files":[{"id":"x","name":"\ud800"}]}'),
    ("drive",b'{"files":[{"id":"x","name":"\udc00"}]}'),
])
async def test_unpaired_surrogates_are_rejected_by_both_providers(action,raw):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,content=raw))) as client:
        with pytest.raises(ValueError,match="valid JSON"):
            if action=="sheets":
                await read_sheets_preview(client,"synthetic-token",{"spreadsheet_id":"abc","range":"A1"})
            else:
                await search_google_metadata(client,"synthetic-token",{"max_results":1},sheets=False)

@pytest.mark.asyncio
async def test_valid_surrogate_pair_roundtrips_utf8():
    raw=b'{"values":[["\ud83d\ude00"]]}'
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,content=raw))) as client:
        result=await read_sheets_preview(client,"synthetic-token",{"spreadsheet_id":"abc","range":"A1"})
    assert result["data"]["values"]==[["😀"]]
