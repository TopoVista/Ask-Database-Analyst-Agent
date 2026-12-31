"""Dormant bounded trusted witness adapter for captured PostgreSQL objects.

Only authorized callers may construct input from retained server metadata. This
adapter has no auth, database, configured storage, live source, query execution,
or model dependencies. A bounded reader is explicitly injected. It independently
hashes returned bytes and inspects Parquet footer schema, never decodes rows.
Declared report grain/period remain unmeasured; physical schema is not semantics.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import re
from typing import Protocol
from uuid import UUID

from app.infrastructure.capture.postgres import PostgresSnapshotCapture, SnapshotCaptureError
from app.services.authored_binding import Capture, CaptureEvidence, Column, Source, Table
from app.services.authored_definition_template import Scope

_SHA = re.compile(r"[0-9a-f]{64}\Z")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}\Z")
_MANIFEST_LIMIT = 256 * 1024
_OBJECT_LIMIT = 8 * 1024 * 1024
_ROW_LIMIT = 20_000
_TABLE_LIMIT = 16
_COLUMN_LIMIT = 128
# Match the bounded existing PostgreSQL capture encoding, but do not infer
# original database types from physical strings/decimals alone.
_LOGICAL_TYPES = {
    "bool": {"boolean"},
    "int2": {"smallint"},
    "int4": {"integer"},
    "int8": {"bigint"},
    "float4": {"real"},
    "float8": {"double precision"},
    "text": {"text"},
    "varchar": {"character varying"},
    "bpchar": {"character"},
    "date": {"date"},
    "timestamp": {"timestamp without time zone"},
    "timestamptz": {"timestamp with time zone"},
    "numeric": {"numeric", "decimal"},
}


class WitnessError(ValueError):
    """Safe reason code, never embeds storage keys or source content."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class BoundedReader(Protocol):
    def read_limited(self, workspace_id: UUID, key: str, max_bytes: int) -> bytes: ...


@dataclass(frozen=True)
class RetainedCapture:
    capture: Capture
    manifest_uri: str
    source_snapshot_at: datetime | None
    row_count: int
    byte_size: int
    schema_json: dict


@dataclass(frozen=True)
class VerifiedCapture:
    evidence: CaptureEvidence
    source_snapshot_at: datetime
    selected_row_count: int
    physical_schema_hash: str
    scope_verification: str = "ATTESTED_ONLY_NOT_MEASURED"


def _check(ok: bool, code: str) -> None:
    if not ok:
        raise WitnessError(code)


def _hash(value: object) -> bool:
    return isinstance(value, str) and _SHA.fullmatch(value) is not None


def _positive_int(value: object) -> bool:
    return type(value) is int and value >= 0


def _unique_json(pairs):
    out = {}
    for key, value in pairs:
        _check(key not in out, "MANIFEST_DUPLICATE_KEY")
        out[key] = value
    return out


def _bounded_read(reader: BoundedReader, workspace: UUID, key: str, maximum: int) -> bytes:
    try:
        body = reader.read_limited(workspace, key, maximum)
    except (OSError, ValueError, KeyError) as exc:
        raise WitnessError("CAPTURE_BYTES_UNAVAILABLE") from exc
    _check(type(body) is bytes and len(body) <= maximum, "CAPTURE_BYTES_OUT_OF_BUDGET")
    return body


def _scope_table(entry: dict) -> tuple[str, str]:
    schema, table = entry.get("schema"), entry.get("table")
    _check(
        isinstance(schema, str)
        and _IDENT.fullmatch(schema) is not None
        and isinstance(table, str)
        and _IDENT.fullmatch(table) is not None,
        "TABLE_ID_UNSUPPORTED",
    )
    return schema, table


def _column_metadata(entry: dict) -> tuple[Column, ...]:
    columns = entry.get("columns")
    _check(
        isinstance(columns, list) and 0 < len(columns) <= _COLUMN_LIMIT, "COLUMN_METADATA_INVALID"
    )
    result = []
    for column in columns:
        _check(isinstance(column, dict), "COLUMN_METADATA_INVALID")
        name, kind, udt = column.get("column_name"), column.get("data_type"), column.get("udt_name")
        _check(
            isinstance(name, str) and _IDENT.fullmatch(name) is not None, "COLUMN_METADATA_INVALID"
        )
        _check(
            isinstance(udt, str)
            and isinstance(kind, str)
            and kind in _LOGICAL_TYPES.get(udt, set()),
            "COLUMN_TYPE_UNSUPPORTED",
        )
        _check(column.get("is_nullable") in ("YES", "NO"), "COLUMN_METADATA_INVALID")
        if udt == "numeric":
            precision, scale = column.get("numeric_precision"), column.get("numeric_scale")
            _check(
                type(precision) is int
                and type(scale) is int
                and 1 <= precision <= 38
                and 0 <= scale <= precision,
                "COLUMN_TYPE_UNSUPPORTED",
            )
        result.append(Column(name, kind))
    _check(len({item.name.lower() for item in result}) == len(result), "COLUMN_NAMES_AMBIGUOUS")
    return tuple(result)


def _snapshot_time(value: object, retained: datetime | None) -> datetime:
    try:
        actual = datetime.fromisoformat(value) if isinstance(value, str) else None
        _check(
            actual is not None
            and actual.tzinfo is not None
            and actual.utcoffset() is not None
            and retained is not None
            and retained.tzinfo is not None
            and retained.utcoffset() is not None
            and actual == retained,
            "CAPTURE_TIME_UNVERIFIED",
        )
        assert actual is not None
        return actual
    except (TypeError, ValueError) as exc:
        raise WitnessError("CAPTURE_TIME_UNVERIFIED") from exc


def inspect_capture(
    reader: BoundedReader, source: Source, retained: RetainedCapture, scope: Scope
) -> VerifiedCapture:
    """Read only the exact manifest and selected object with fixed upper bounds.

    Caller must already have authorized source/capture rows and ownership. No
    client-provided key/hashes. Logical type is retained+manifest metadata after
    verifying corresponding exact Arrow encoding; never derived from string
    display alone. Unsupported metadata is rejected rather than coerced.
    """
    capture = retained.capture
    _check(
        source.source_type == "postgresql"
        and capture.source_id == source.id
        and capture.status == "ready",
        "CAPTURE_SCOPE_MISMATCH",
    )
    _check(_hash(capture.content_hash), "CAPTURE_HASH_INVALID")
    _check(
        _positive_int(retained.row_count)
        and retained.row_count <= _ROW_LIMIT
        and _positive_int(retained.byte_size)
        and 0 < retained.byte_size <= _OBJECT_LIMIT,
        "CAPTURE_METADATA_OUT_OF_BUDGET",
    )
    try:
        scope.validate()
    except (TypeError, ValueError) as exc:
        raise WitnessError("DECLARED_SCOPE_INVALID") from exc
    prefix = f"workspaces/{source.workspace_id}/a/"
    key = retained.manifest_uri
    _check(
        isinstance(key, str) and key.startswith(prefix) and key.endswith("/manifest.json"),
        "MANIFEST_KEY_INVALID",
    )
    try:
        attempt = UUID(key[len(prefix) : -len("/manifest.json")])
    except (TypeError, ValueError) as exc:
        raise WitnessError("MANIFEST_KEY_INVALID") from exc
    attempt_prefix = f"{prefix}{attempt}"
    _check(key == f"{attempt_prefix}/manifest.json", "MANIFEST_KEY_INVALID")
    raw = _bounded_read(reader, source.workspace_id, key, _MANIFEST_LIMIT)
    observed_manifest = hashlib.sha256(raw).hexdigest()
    _check(observed_manifest == capture.content_hash, "MANIFEST_HASH_MISMATCH")
    try:
        manifest = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_json)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise WitnessError("MANIFEST_INVALID") from exc
    _check(
        isinstance(manifest, dict)
        and manifest.get("format_version") == 2
        and manifest.get("consistency_level") == "postgresql_repeatable_read"
        and manifest.get("source_id") == str(source.id)
        and manifest.get("attempt_id") == str(attempt),
        "MANIFEST_SCOPE_MISMATCH",
    )
    timestamp = _snapshot_time(manifest.get("source_snapshot_at"), retained.source_snapshot_at)
    tables = manifest.get("tables")
    _check(
        isinstance(tables, list)
        and 0 < len(tables) <= _TABLE_LIMIT
        and isinstance(retained.schema_json, dict)
        and retained.schema_json.get("tables") == tables,
        "MANIFEST_SCHEMA_MISMATCH",
    )
    normalized = []
    selected = None
    total_rows = total_bytes = 0
    for index, entry in enumerate(tables):
        _check(isinstance(entry, dict), "MANIFEST_SCHEMA_MISMATCH")
        schema, table = _scope_table(entry)
        columns = _column_metadata(entry)
        normalized.append(Table(schema, table, columns))
        obj, rows = entry.get("object"), entry.get("row_count")
        _check(
            isinstance(obj, dict)
            and obj.get("key") == f"{attempt_prefix}/tables/{index}.parquet"
            and _hash(obj.get("sha256"))
            and _positive_int(obj.get("bytes"))
            and obj["bytes"] > 0
            and _positive_int(rows),
            "MANIFEST_OBJECT_INVALID",
        )
        total_rows += rows
        total_bytes += obj["bytes"]
        if (schema, table) == (scope.schema, scope.table):
            _check(selected is None, "TABLE_NAMES_AMBIGUOUS")
            selected = (entry, normalized[-1])
    _check(
        len({item.table.lower() for item in normalized}) == len(normalized), "TABLE_NAMES_AMBIGUOUS"
    )
    _check(tuple(normalized) == capture.tables, "RETAINED_SCHEMA_MISMATCH")
    _check(
        _positive_int(manifest.get("row_count"))
        and manifest["row_count"] == total_rows == retained.row_count
        and _positive_int(manifest.get("byte_size"))
        and manifest["byte_size"] == total_bytes == retained.byte_size,
        "CAPTURE_COUNTS_MISMATCH",
    )
    _check(selected is not None, "SELECTED_TABLE_UNAVAILABLE")
    assert selected is not None
    entry, table = selected
    obj = entry["object"]
    body = _bounded_read(reader, source.workspace_id, obj["key"], min(_OBJECT_LIMIT, obj["bytes"]))
    observed_object = hashlib.sha256(body).hexdigest()
    _check(len(body) == obj["bytes"] and observed_object == obj["sha256"], "OBJECT_HASH_MISMATCH")
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq

        # Reuse the actual captured type-to-Arrow contract. Only metadata/footer
        # read: no row decode, DuckDB, SQL, decompression of data pages, or source.
        expected = PostgresSnapshotCapture._arrow_schema(entry["columns"])
        parquet = pq.ParquetFile(
            pa.BufferReader(body),
            thrift_string_size_limit=_MANIFEST_LIMIT,
            thrift_container_size_limit=100_000,
        )
        physical = parquet.schema_arrow
        _check(physical.equals(expected, check_metadata=False), "PHYSICAL_SCHEMA_MISMATCH")
        _check(parquet.metadata.num_rows == entry["row_count"], "OBJECT_ROW_COUNT_MISMATCH")
        physical_hash = hashlib.sha256(
            physical.remove_metadata().serialize().to_pybytes()
        ).hexdigest()
    except ImportError as exc:
        raise WitnessError("PARQUET_SUPPORT_UNAVAILABLE") from exc
    except WitnessError:
        raise
    except (SnapshotCaptureError, OSError, TypeError, ValueError, OverflowError) as exc:
        raise WitnessError("PARQUET_METADATA_INVALID") from exc
    evidence = CaptureEvidence(
        capture.id,
        source.id,
        observed_manifest,
        tuple((item.schema, item.table) for item in normalized),
        table,
        obj["sha256"],
        observed_object,
    )
    return VerifiedCapture(evidence, timestamp, entry["row_count"], physical_hash)


def verify_reference_compatibility(reference: VerifiedCapture, current: VerifiedCapture) -> None:
    """Verify same source and selected physical contract including numeric precision.

    Distinct capture IDs and exact later timestamps are checked separately when
    comparing old/new. A reference itself may also be one comparison input.
    """
    _check(
        reference.evidence.source_id == current.evidence.source_id
        and reference.evidence.selected_table == current.evidence.selected_table
        and reference.physical_schema_hash == current.physical_schema_hash,
        "REFERENCE_PHYSICAL_SCOPE_MISMATCH",
    )


def verify_capture_chronology(old: VerifiedCapture, new: VerifiedCapture) -> None:
    """Strict order by exact source snapshot timestamp verified by inspect_capture."""
    _check(
        old.evidence.source_id == new.evidence.source_id
        and old.evidence.version_id != new.evidence.version_id
        and old.source_snapshot_at < new.source_snapshot_at,
        "CAPTURE_CHRONOLOGY_UNVERIFIED",
    )
