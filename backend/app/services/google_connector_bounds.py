"""Read-only Google preview guardrails; no credentials or network at preflight."""
from __future__ import annotations

import asyncio
import json
import math
import re
from typing import Any
from urllib.parse import quote

MAX_SHEET_ROWS = 50
MAX_SHEET_COLUMNS = 26
MAX_VALUES_BYTES = 512 * 1024
MAX_METADATA_BYTES = 128 * 1024
# Restricted A1 subset: optional literal sheet title, one cell or closed
# rectangle. Named, whole-column, whole-row, and open-ended ranges are refused.
_A1 = re.compile(
    r"(?:(?:'(?:[^'\x00-\x1f\x7f]|'')+'|[A-Za-z0-9_][A-Za-z0-9_ -]{0,99})!)?"
    r"([A-Za-z]{1,3})([1-9][0-9]{0,7})(?::([A-Za-z]{1,3})([1-9][0-9]{0,7}))?"
)
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


def _column(value: str) -> int:
    index = 0
    for character in value.upper():
        index = index * 26 + ord(character) - ord("A") + 1
    return index


def bounded_sheet_range(params: dict[str, Any]) -> tuple[str, str, int, int]:
    spreadsheet_id, name = params.get("spreadsheet_id"), params.get("range")
    if not isinstance(spreadsheet_id, str) or not _ID.fullmatch(spreadsheet_id):
        raise ValueError("spreadsheet_id must be a Google spreadsheet identifier, not a URL.")
    if not isinstance(name, str) or len(name) > 160:
        raise ValueError("An explicit bounded A1 range is required (example: A1:F30).")
    match = _A1.fullmatch(name)
    if not match:
        raise ValueError("Use an explicit A1 cell or closed rectangle, at most 50 rows by 26 columns.")
    c1, r1, c2, r2 = match.groups()
    start_col, end_col = _column(c1), _column(c2 or c1)
    start_row, end_row = int(r1), int(r2 or r1)
    rows, columns = end_row - start_row + 1, end_col - start_col + 1
    if not (1 <= rows <= MAX_SHEET_ROWS and 1 <= columns <= MAX_SHEET_COLUMNS and end_row <= 10_000_000 and end_col <= 18_278):
        raise ValueError("A1 rectangle must be increasing and bounded to 50 rows by 26 columns.")
    return spreadsheet_id, name, rows, columns


def bounded_metadata_params(params: dict[str, Any], *, sheets: bool) -> tuple[int, str]:
    maximum = 10 if sheets else 15
    count = params.get("max_results", 5 if sheets else 6)
    term = params.get("query", "")
    if type(count) is not int or not 1 <= count <= maximum:
        raise ValueError(f"max_results must be an integer from 1 through {maximum}.")
    if not isinstance(term, str) or len(term) > 120 or any(ord(c) < 32 for c in term):
        raise ValueError("Search query must be plain text up to 120 characters.")
    term = term.strip().replace("\\", "\\\\").replace("'", "\\'")
    clauses = ["trashed=false"]
    if sheets:
        clauses.insert(0, "mimeType='application/vnd.google-apps.spreadsheet'")
    if term:
        clauses.append(f"name contains '{term}'")
    return count, " and ".join(clauses)


def preflight_google_preview(plugin_id: str, action: str, params: dict[str, Any]) -> None:
    if plugin_id == "gsheets":
        if action == "read_sheet":
            bounded_sheet_range(params)
        elif action == "list_sheets":
            bounded_metadata_params(params, sheets=True)
        else:
            raise ValueError("Unsupported Google Sheets action.")
    elif plugin_id == "gdrive":
        if action != "search_files":
            raise ValueError("Google Drive integration supports file metadata search only.")
        bounded_metadata_params(params, sheets=False)


async def _bounded_json(client, url: str, *, headers: dict, params: dict | None, byte_limit: int) -> dict:
    # Request identity encoding and reject unexpected compression before
    # reading. Cap both advertised and actual streamed payload bytes.
    bounded_headers = {**headers, "Accept-Encoding": "identity"}
    try:
        async with asyncio.timeout(15):
            async with client.stream("GET", url, headers=bounded_headers, params=params) as response:
                response.raise_for_status()
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise ValueError("Provider returned unsupported compressed preview data.")
                size = response.headers.get("content-length")
                if size is not None:
                    if not size.isdecimal() or int(size) > byte_limit:
                        raise ValueError("Provider preview exceeds the response byte limit.")
                body = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=16_384):
                    if len(body) + len(chunk) > byte_limit:
                        raise ValueError("Provider preview exceeds the response byte limit.")
                    body.extend(chunk)
    except TimeoutError as exc:
        raise ValueError("Provider preview exceeded the total time limit.") from exc
    try:
        def reject_nonfinite(_: str):
            raise ValueError("Non-finite JSON number is not allowed.")
        def finite_float(value: str) -> float:
            number = float(value)
            if not math.isfinite(number):
                raise ValueError("Non-finite JSON number is not allowed.")
            return number
        result = json.loads(body, parse_constant=reject_nonfinite, parse_float=finite_float)
        # Reject unpaired escaped surrogate code points before JSONResponse.
        # Valid UTF-16 pairs decoded by json.loads survive strict UTF-8 encoding.
        json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8", errors="strict")
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("Provider preview did not contain valid JSON.") from exc
    if not isinstance(result, dict):
        raise ValueError("Provider preview returned an unexpected response.")
    return result


async def read_sheets_preview(client, token: str, params: dict[str, Any]) -> dict:
    spreadsheet_id, name, rows, columns = bounded_sheet_range(params)
    url = "https://sheets.googleapis.com/v4/spreadsheets/" + quote(spreadsheet_id, safe="") + "/values/" + quote(name, safe="")
    data = await _bounded_json(client, url, headers={"Authorization":f"Bearer {token}"}, params={"majorDimension":"ROWS"}, byte_limit=MAX_VALUES_BYTES)
    values = data.get("values", [])
    if not isinstance(values, list) or len(values) > rows or any(
        not isinstance(row, list) or len(row) > columns or any(type(cell) not in {str,int,float,bool,type(None)} for cell in row)
        for row in values
    ):
        raise ValueError("Provider returned values outside the requested preview rectangle.")
    return {"plugin_id":"gsheets","action":"read_sheet","success":True,
            "summary":f"Read {len(values)} row(s) from the bounded Google Sheets preview.",
            "items":[{"row":row} for row in values],
            "data":{"values":values,"range":name,"scope":"bounded_preview_not_historical_snapshot"}}


async def search_google_metadata(client, token: str, params: dict[str, Any], *, sheets: bool) -> dict:
    count, query = bounded_metadata_params(params, sheets=sheets)
    fields = ("id","name","modifiedTime","webViewLink") if sheets else ("id","name","mimeType","modifiedTime","webViewLink")
    data = await _bounded_json(client, "https://www.googleapis.com/drive/v3/files", headers={"Authorization":f"Bearer {token}"}, params={"q":query,"pageSize":count,"fields":"files("+",".join(fields)+")"}, byte_limit=MAX_METADATA_BYTES)
    files = data.get("files", [])
    if not isinstance(files,list) or len(files)>count or not all(isinstance(file,dict) for file in files):
        raise ValueError("Provider returned metadata outside the requested result count.")
    # Never pass arbitrary extra provider fields or document contents.
    items = [{key:file[key] for key in fields if isinstance(file.get(key),str)} for file in files]
    return {"plugin_id":"gsheets" if sheets else "gdrive","action":"list_sheets" if sheets else "search_files",
            "success":True,"summary":f"Found {len(items)} file metadata result(s); content not fetched.","items":items}
