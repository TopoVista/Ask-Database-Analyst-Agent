"""Pure validation for source-bound immutable metric definition pairs."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from metrictrace_sdk.core import validate_metric_sql, validate_local_numeric_capabilities
from metrictrace_sdk.lineage import inspect_sql_lineage, LineageError

SCOPE_SCHEMA = "metrictrace.metric_pair_scope/1"


class MetricPairConflict(ValueError):
    """The metric name already exists; no definition was overwritten."""


def _text(value: str, label: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit or any(ord(c)<32 for c in value):
        raise ValueError(f"{label} must be nonempty text up to {limit} characters.")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError as exc:
        raise ValueError(f"{label} contains malformed Unicode.") from exc
    return value.strip()


def _window(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except (ValueError,TypeError) as exc:
        raise ValueError("Window boundaries must be ISO 8601 dates with explicit UTC offsets.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Window boundaries must include explicit UTC offsets.")
    try:
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Window boundary is outside the representable UTC range.") from exc


def build_metric_pair(
    *, source_id: str, name: str, unit: str, currency: str | None,
    grain: str, window_start: str, window_end: str, timezone_name: str,
    original_sql: str, revised_sql: str, allowed_tables: set[str],
) -> dict:
    name, unit, grain = _text(name,"Metric name",255),_text(unit,"Unit",64),_text(grain,"Grain",255)
    if currency is not None:
        currency=_text(currency,"Currency",3).upper()
        if not re.fullmatch(r"[A-Z]{3}",currency):
            raise ValueError("Currency must be a three-letter code.")
    timezone_name=_text(timezone_name,"Time zone",64)
    try:
        ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Use a valid IANA time zone (for example UTC or Asia/Kolkata).") from exc
    start,end=_window(window_start),_window(window_end)
    if start>=end:
        raise ValueError("Window start must precede window end.")
    if not allowed_tables:
        raise ValueError("No captured table names are authorized for this source.")
    statements=[]
    try:
        for sql in (original_sql,revised_sql):
            if not isinstance(sql,str) or not sql.strip() or len(sql)>8000:
                raise ValueError("Each SQL definition must be nonempty and at most 8000 characters.")
            clean=validate_metric_sql(sql,allowed_tables)
            validate_local_numeric_capabilities(clean,False)
            lineage=inspect_sql_lineage(clean,sorted(allowed_tables))
            if not lineage["source_tables"]:
                raise ValueError("Each definition must reference a table in the selected source.")
            statements.append({"sql":clean,"sha256":hashlib.sha256(clean.encode("utf-8")).hexdigest()})
    except (ValueError,LineageError):
        raise
    except Exception as exc:
        # Parser exceptions may contain arbitrary user SQL. Never execute SQL
        # or return a traceback; only validated definitions are persisted.
        raise ValueError("A SQL definition could not be validated as bounded read-only SQL.") from exc
    if statements[0]["sha256"]==statements[1]["sha256"]:
        raise ValueError("Original and revised SQL definitions must differ.")
    scope={
        "schema":SCOPE_SCHEMA,"source_id":source_id,"name":name,"unit":unit,"currency":currency,
        "grain":grain,"window_start_utc":start.isoformat(),"window_end_utc":end.isoformat(),
        "timezone":timezone_name,"window_end_exclusive":True,
        "original_sql_sha256":statements[0]["sha256"],"revised_sql_sha256":statements[1]["sha256"],
        "boundary":"Declared comparison scope; static SQL validation does not prove business meaning, completeness, or matching historical windows.",
    }
    return {"name":name,"unit":unit,"currency":currency,"scope":scope,"definitions":statements}


def encode_scope(scope: dict) -> str:
    return json.dumps(scope,sort_keys=True,separators=(",",":"),ensure_ascii=False)


def decode_scope(description: str) -> dict | None:
    """Legacy human descriptions are not treated as structured scope."""
    try:
        scope=json.loads(description)
    except (TypeError,ValueError):
        return None
    if isinstance(scope,dict) and scope.get("schema")==SCOPE_SCHEMA:
        if not isinstance(scope.get("source_id"),str):
            raise ValueError("Metric comparison scope is invalid.")
        return scope
    return None
