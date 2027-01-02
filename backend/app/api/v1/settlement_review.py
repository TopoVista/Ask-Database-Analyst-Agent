"""Authenticated, stateless review of two explicitly selected CSV exports."""
from __future__ import annotations

import csv
from functools import partial
import hashlib
import io

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.datastructures import UploadFile
from starlette.responses import JSONResponse

from app.dependencies import get_current_user
from app.schemas.auth import AuthenticatedUser
from app.specialists.settlement_review import MAX_ROWS, settlement_review

router = APIRouter(prefix="/analytics", tags=["analytics"])
_MAX_BYTES = 1024 * 1024
_PAYMENT_HEADERS = ("payment_id", "amount", "currency", "captured_at")
_PAYOUT_HEADERS = ("payout_id", "payment_id", "amount", "currency", "settled_at")
_FIELDS = {"payments", "payouts", "window_start", "window_end", "observed_through",
           "confirm_selected_feeds", "assert_complete_observation"}
_WORKERS = anyio.CapacityLimiter(2)


def _read_csv(content: bytes, headers: tuple[str, ...], budget: int) -> list[dict[str, str]]:
    try:
        reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        if tuple(next(reader, [])) != headers:
            raise ValueError("Use the exact listed CSV headers in the specified order.")
        rows: list[dict[str, str]] = []
        for row in reader:
            if len(rows) >= budget:
                raise ValueError("Combined payment and payout inputs are limited to 500 rows; no partial result.")
            if len(row) != len(headers):
                raise ValueError("Each CSV record must contain exactly the declared fields.")
            rows.append(dict(zip(headers, row)))
        return rows
    except (UnicodeError, csv.Error):
        raise ValueError("Upload well-formed UTF-8 CSV exports.") from None


def _review(payments: bytes, payouts: bytes, *, fields: dict[str, str]) -> dict:
    pay = _read_csv(payments, _PAYMENT_HEADERS, MAX_ROWS)
    settle = _read_csv(payouts, _PAYOUT_HEADERS, MAX_ROWS - len(pay))
    result = settlement_review(pay, settle, window_start=fields["window_start"],
        window_end=fields["window_end"], observed_through=fields["observed_through"],
        confirm_selected_feeds=fields["confirm_selected_feeds"] == "true",
        assert_complete_observation=fields["assert_complete_observation"] == "true")
    result["source_evidence"] = {"payments": {"sha256": hashlib.sha256(payments).hexdigest(), "bytes": len(payments)},
                                 "payouts": {"sha256": hashlib.sha256(payouts).hexdigest(), "bytes": len(payouts)}}
    return result


@router.post("/settlement-review", summary="Review observed payment and payout CSV exports")
async def observed_settlement_review(request: Request, current_user: AuthenticatedUser = Depends(get_current_user)):
    # The two inputs are explicitly selected exports, not database connections.
    # Manual form validation avoids echoing arbitrary input via validation errors.
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data;"):
        raise HTTPException(422, "Select two CSV files and explicit observation scope.")
    try:
        async with request.form(max_files=2, max_fields=5) as form:
            if len(form.multi_items()) != len(_FIELDS) or set(form.keys()) != _FIELDS:
                raise HTTPException(422, "Select two CSV files and the required observation fields.")
            payment_file, payout_file = form["payments"], form["payouts"]
            if not all(isinstance(file, UploadFile) and (file.filename or "").lower().endswith(".csv")
                       for file in (payment_file, payout_file)):
                raise HTTPException(422, "Select two CSV exports.")
            fields = {key: form[key] for key in _FIELDS - {"payments", "payouts"}}
            if any(not isinstance(value, str) or len(value) > 32 for value in fields.values()):
                raise HTTPException(422, "Invalid observation scope.")
            if fields["confirm_selected_feeds"] != "true" or fields["assert_complete_observation"] not in {"true", "false"}:
                raise HTTPException(422, "Confirm selected successful-payment and settlement feeds; coverage assertion must be explicit.")
            payments = await payment_file.read(_MAX_BYTES + 1)
            payouts = await payout_file.read(max(0, _MAX_BYTES - len(payments)) + 1)
            if len(payments) + len(payouts) > _MAX_BYTES:
                raise HTTPException(413, "Combined CSV exports exceed 1 MiB.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "Unable to read the selected multipart CSV exports.") from None
    try:
        result = await anyio.to_thread.run_sync(partial(_review, payments, payouts, fields=fields),
                                                abandon_on_cancel=False, limiter=_WORKERS)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@router.post("/settlement-review/database", summary="Review selected PostgreSQL payment and payout base tables")
async def observed_database_settlement_review(request: Request, current_user: AuthenticatedUser = Depends(get_current_user)):
    import asyncio
    import json
    from uuid import UUID
    from app.models.database import get_sessionmaker
    from app.services.connection_service import ConnectionService
    from app.services.user_service import ensure_user
    from app.services.settlement_database import validate_selection, review_database

    fields = {"connection_id", "schema", "payment_table", "payout_table", "window_start",
              "window_end", "observed_through", "confirm_selected_feeds", "assert_complete_observation"}
    try:
        if not request.headers.get("content-type", "").lower().startswith("application/json"):
            raise ValueError("Expected JSON.")
        payload = bytearray()
        async for chunk in request.stream():
            if len(payload) + len(chunk) > 4096:
                raise HTTPException(413, "Source selection exceeds the 4 KiB input limit.")
            payload.extend(chunk)
        body = json.loads(payload)
        if not isinstance(body, dict) or set(body) != fields or body.get("confirm_selected_feeds") is not True \
                or type(body.get("assert_complete_observation")) is not bool:
            raise ValueError("Confirm the selected successful-payment and settlement feeds and scope.")
        if not all(isinstance(body[key], str) and len(body[key]) <= 63 for key in fields - {"confirm_selected_feeds", "assert_complete_observation"}):
            raise ValueError("Invalid source selection or observation scope.")
        connection_id = str(UUID(body["connection_id"]))
        validate_selection(body["schema"], body["payment_table"], body["payout_table"],
                           body["window_start"], body["window_end"], body["observed_through"])
    except (ValueError, TypeError, KeyError):
        raise HTTPException(422, "Invalid source selection, confirmation or UTC window.") from None
    try:
        async with get_sessionmaker()() as db:
            user = await ensure_user(db, current_user)
            if user.id is None:
                raise HTTPException(403, "Authenticated owner is required.")
            service = ConnectionService(db)
            connection = await service.get_connection(connection_id, user.id)
            if not connection or not connection.is_active or connection.db_type.lower() not in {"postgres", "postgresql"}:
                raise HTTPException(404, "Owned PostgreSQL connection not found.")
            connection_string = service.build_connection_string(connection)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "Selected connection is not usable for this review.") from None
    try:
        async with _WORKERS:
            result = await review_database(connection_string, connection_id=connection_id,
                **{key: body[key] for key in fields - {"connection_id", "confirm_selected_feeds"}})
        return JSONResponse(result, headers={"Cache-Control": "no-store"})
    except asyncio.TimeoutError:
        raise HTTPException(504, "Selected database review timed out. Narrow the indexed window.") from None
    except ValueError:
        raise HTTPException(422, "Selected feed fields, values, time window or 500-row combined limit are invalid.") from None
    except Exception:
        raise HTTPException(503, "Selected database review could not complete. No partial results were returned.") from None
