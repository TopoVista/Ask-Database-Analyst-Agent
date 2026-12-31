"""In-memory synthetic capture bytes only. No source, SQL, provider or storage calls."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from uuid import uuid4

import pytest
import pyarrow as pa
import pyarrow.parquet as pq

from app.services.authored_binding import Capture, Column, Source, Table
from app.services.authored_capture_witness import (
    RetainedCapture,
    WitnessError,
    inspect_capture,
    verify_capture_chronology,
    verify_reference_compatibility,
)
from app.services.authored_definition_template import Scope


class Reader:
    def __init__(self):
        self.objects = {}
        self.calls = []

    def read_limited(self, workspace_id, key, maximum):
        self.calls.append((workspace_id, key, maximum))
        return self.objects[key]


def sha(body):
    return hashlib.sha256(body).hexdigest()


def encode(manifest):
    return json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()


def make_capture(source, reader, when, precision=10, schema_kind="numeric", physical_kind=None):
    attempt = uuid4()
    prefix = f"workspaces/{source.workspace_id}/a/{attempt}"
    uri = prefix + "/manifest.json"
    obj = prefix + "/tables/0.parquet"
    physical_type = physical_kind or pa.decimal128(precision, 2)
    value = "1" if pa.types.is_string(physical_type) else Decimal("1.00")
    data = pa.Table.from_arrays(
        [pa.array([value], type=physical_type), pa.array(["paid"], type=pa.string())],
        schema=pa.schema(
            [
                pa.field("amount", physical_type, nullable=False),
                pa.field("status", pa.string(), nullable=True),
            ]
        ),
    )
    sink = pa.BufferOutputStream()
    pq.write_table(data, sink)
    body = sink.getvalue().to_pybytes()
    columns = [
        {
            "column_name": "amount",
            "data_type": schema_kind,
            "udt_name": "numeric",
            "is_nullable": "NO",
            "numeric_precision": precision,
            "numeric_scale": 2,
        },
        {"column_name": "status", "data_type": "text", "udt_name": "text", "is_nullable": "YES"},
    ]
    table = {
        "schema": "public",
        "table": "sales",
        "columns": columns,
        "primary_key": [],
        "foreign_keys": [],
        "arrow_schema": str(data.schema),
        "row_count": 1,
        "object": {"key": obj, "sha256": sha(body), "bytes": len(body)},
        "valid_time": None,
    }
    manifest = {
        "format_version": 2,
        "consistency_level": "postgresql_repeatable_read",
        "captured_at": when.isoformat(),
        "source_snapshot": "fixture",
        "source_snapshot_at": when.isoformat(),
        "source_id": str(source.id),
        "attempt_id": str(attempt),
        "row_count": 1,
        "byte_size": len(body),
        "tables": [table],
    }
    raw = encode(manifest)
    reader.objects.update({uri: raw, obj: body})
    capture = Capture(
        uuid4(),
        source.id,
        "ready",
        sha(raw),
        (Table("public", "sales", (Column("amount", schema_kind), Column("status", "text"))),),
    )
    return RetainedCapture(capture, uri, when, 1, len(body), {"tables": manifest["tables"]})


@pytest.fixture
def inputs():
    source = Source(uuid4(), uuid4(), "postgresql")
    reader = Reader()
    when = datetime(2026, 12, 1, tzinfo=timezone.utc)
    scope = Scope("public", "sales", "one row per order", "2026-12-01", "2026-12-31")
    retained = make_capture(source, reader, when)
    return reader, source, retained, scope


def rewrite_manifest(reader, retained, edit, sync_schema=True):
    manifest = json.loads(reader.objects[retained.manifest_uri])
    edit(manifest)
    raw = encode(manifest)
    reader.objects[retained.manifest_uri] = raw
    return replace(
        retained,
        capture=replace(retained.capture, content_hash=sha(raw)),
        schema_json={"tables": manifest["tables"]} if sync_schema else retained.schema_json,
    )


def test_real_bytes_and_schema_verified_but_grain_not_measured(inputs):
    reader, source, retained, scope = inputs
    proof = inspect_capture(reader, source, retained, scope)
    obj = retained.schema_json["tables"][0]["object"]
    assert proof.evidence.observed_object_hash == sha(reader.objects[obj["key"]])
    assert proof.evidence.observed_manifest_hash == sha(reader.objects[retained.manifest_uri])
    assert proof.evidence.expected_object_hash == obj["sha256"]
    assert proof.selected_row_count == 1
    assert proof.scope_verification == "ATTESTED_ONLY_NOT_MEASURED"
    assert len(proof.physical_schema_hash) == 64
    assert reader.calls == [
        (source.workspace_id, retained.manifest_uri, 256 * 1024),
        (source.workspace_id, obj["key"], obj["bytes"]),
    ]


@pytest.mark.parametrize(
    "scenario,code",
    [
        ("foreign_source", "CAPTURE_SCOPE_MISMATCH"),
        ("fixture_source", "CAPTURE_SCOPE_MISMATCH"),
        ("not_ready", "CAPTURE_SCOPE_MISMATCH"),
        ("wrong_workspace_uri", "MANIFEST_KEY_INVALID"),
        ("invalid_manifest_hash", "CAPTURE_HASH_INVALID"),
        ("manifest_corruption", "MANIFEST_HASH_MISMATCH"),
        ("manifest_missing", "CAPTURE_BYTES_UNAVAILABLE"),
        ("manifest_oversize", "CAPTURE_BYTES_OUT_OF_BUDGET"),
        ("manifest_duplicate_keys", "MANIFEST_DUPLICATE_KEY"),
        ("manifest_wrong_source", "MANIFEST_SCOPE_MISMATCH"),
        ("manifest_wrong_attempt", "MANIFEST_SCOPE_MISMATCH"),
        ("manifest_wrong_version", "MANIFEST_SCOPE_MISMATCH"),
        ("time_unverified", "CAPTURE_TIME_UNVERIFIED"),
        ("missing_scope_table", "SELECTED_TABLE_UNAVAILABLE"),
        ("schema_metadata_drift", "MANIFEST_SCHEMA_MISMATCH"),
        ("unknown_type", "COLUMN_TYPE_UNSUPPORTED"),
        ("ambiguous_names", "COLUMN_NAMES_AMBIGUOUS"),
        ("wrong_object_path", "MANIFEST_OBJECT_INVALID"),
        ("wrong_object", "OBJECT_HASH_MISMATCH"),
        ("missing_object", "CAPTURE_BYTES_UNAVAILABLE"),
        ("oversize_object", "CAPTURE_BYTES_OUT_OF_BUDGET"),
        ("row_count", "CAPTURE_COUNTS_MISMATCH"),
        ("physical_type", "PHYSICAL_SCHEMA_MISMATCH"),
        ("metadata_budget", "CAPTURE_METADATA_OUT_OF_BUDGET"),
    ],
)
def test_fail_closed_before_or_after_exact_bounded_reads(inputs, scenario, code):
    reader, source, retained, scope = inputs
    obj = retained.schema_json["tables"][0]["object"]["key"]
    if scenario == "foreign_source":
        source = replace(source, id=uuid4())
    elif scenario == "fixture_source":
        source = replace(source, source_type="fixture")
    elif scenario == "not_ready":
        retained = replace(retained, capture=replace(retained.capture, status="pending"))
    elif scenario == "wrong_workspace_uri":
        source = replace(source, workspace_id=uuid4())
    elif scenario == "invalid_manifest_hash":
        retained = replace(retained, capture=replace(retained.capture, content_hash="z" * 64))
    elif scenario == "manifest_corruption":
        reader.objects[retained.manifest_uri] += b" "
    elif scenario == "manifest_missing":
        del reader.objects[retained.manifest_uri]
    elif scenario == "manifest_oversize":
        reader.objects[retained.manifest_uri] = b" " * (256 * 1024 + 1)
    elif scenario == "manifest_duplicate_keys":
        raw = reader.objects[retained.manifest_uri]
        raw = b'{"format_version":2,' + raw[1:]
        reader.objects[retained.manifest_uri] = raw
        retained = replace(retained, capture=replace(retained.capture, content_hash=sha(raw)))
    elif scenario == "manifest_wrong_source":
        retained = rewrite_manifest(reader, retained, lambda m: m.update(source_id=str(uuid4())))
    elif scenario == "manifest_wrong_attempt":
        retained = rewrite_manifest(reader, retained, lambda m: m.update(attempt_id=str(uuid4())))
    elif scenario == "manifest_wrong_version":
        retained = rewrite_manifest(reader, retained, lambda m: m.update(format_version=3))
    elif scenario == "time_unverified":
        retained = replace(retained, source_snapshot_at=None)
    elif scenario == "missing_scope_table":
        scope = replace(scope, table="other")
    elif scenario == "schema_metadata_drift":
        retained = rewrite_manifest(
            reader,
            retained,
            lambda m: m["tables"][0]["columns"][0].update(numeric_precision=11),
            False,
        )
    elif scenario == "unknown_type":
        retained = rewrite_manifest(
            reader, retained, lambda m: m["tables"][0]["columns"][0].update(data_type="money")
        )
    elif scenario == "ambiguous_names":
        retained = rewrite_manifest(
            reader, retained, lambda m: m["tables"][0]["columns"][1].update(column_name="AMOUNT")
        )
    elif scenario == "wrong_object_path":
        retained = rewrite_manifest(
            reader,
            retained,
            lambda m: m["tables"][0]["object"].update(
                key=f"workspaces/{source.workspace_id}/a/{uuid4()}/tables/0.parquet"
            ),
        )
    elif scenario == "wrong_object":
        body = bytearray(reader.objects[obj])
        body[4] ^= 1
        reader.objects[obj] = bytes(body)
    elif scenario == "missing_object":
        del reader.objects[obj]
    elif scenario == "oversize_object":
        reader.objects[obj] += b"x"
    elif scenario == "row_count":
        retained = replace(retained, row_count=2)
    elif scenario == "physical_type":
        retained = make_capture(
            source, reader, retained.source_snapshot_at, physical_kind=pa.string()
        )
    elif scenario == "metadata_budget":
        retained = replace(retained, row_count=20_001)
    with pytest.raises(WitnessError, match=code):
        inspect_capture(reader, source, retained, scope)
    assert all(call[0] == source.workspace_id for call in reader.calls)
    assert len(reader.calls) <= 2


def test_verified_chronology_and_reference_contract(inputs):
    reader, source, retained, scope = inputs
    first = inspect_capture(reader, source, retained, scope)
    later = make_capture(source, reader, retained.source_snapshot_at + timedelta(days=1))
    second = inspect_capture(reader, source, later, scope)
    verify_capture_chronology(first, second)
    verify_reference_compatibility(first, second)
    with pytest.raises(WitnessError, match="CAPTURE_CHRONOLOGY_UNVERIFIED"):
        verify_capture_chronology(second, first)
    with pytest.raises(WitnessError, match="CAPTURE_CHRONOLOGY_UNVERIFIED"):
        verify_capture_chronology(first, first)
    changed_precision = make_capture(source, reader, later.source_snapshot_at, precision=12)
    third = inspect_capture(reader, source, changed_precision, scope)
    with pytest.raises(WitnessError, match="REFERENCE_PHYSICAL_SCOPE_MISMATCH"):
        verify_reference_compatibility(first, third)
