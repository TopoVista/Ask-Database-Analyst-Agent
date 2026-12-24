"""Bounded new-only metadata DB snapshot objects.

No global adapter switch, no automatic quota provisioning or retention deletion.
All writes run in the caller's fenced metadata transaction; never commit here.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, date, timezone
from decimal import Decimal
import sys
import hashlib
import io
import json
import math
import re
from typing import Any
from uuid import UUID
import zipfile

from sqlalchemy import select, update
from app.infrastructure.capture.postgres import CaptureTable, PostgresSnapshotCapture, _TYPE_MAP
from app.models.metrictrace import DatasetVersion, DurableJob, MetricSource, SnapshotByteObject, SnapshotByteQuota

BACKEND = "metadata_postgres_v1"
MAX_OBJECT = 4 * 1024 * 1024
MAX_SNAPSHOT = 8 * 1024 * 1024
MAX_MANIFEST = 256 * 1024
MAX_TABLES = 16
MAX_ROWS = 100_000
MAX_COLUMNS = 64
MAX_DECODED_BYTES = 32 * 1024 * 1024
MAX_KEY_MEMORY = 16 * 1024 * 1024
MAX_WORKSPACE = 32 * 1024 * 1024
MAX_GLOBAL = 128 * 1024 * 1024

class DurableSnapshotError(ValueError):
    """A bounded snapshot could not be admitted or verified."""

class CaptureBaselineConflict(ValueError):
    """A new capture was requested against stale or unconfirmed server history."""

def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()

def _integer(value: Any) -> bool:
    return type(value) is int and value >= 0

def _strict_json(body: bytes) -> dict:
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key]=value
        return result
    def reject(_):
        raise ValueError("Nonfinite JSON value")
    def finite(value):
        number=float(value)
        if not math.isfinite(number): raise ValueError("Nonfinite JSON value")
        return number
    try:
        obj=json.loads(body,object_pairs_hook=unique,parse_constant=reject,parse_float=finite)
        if not isinstance(obj,dict): raise ValueError
        json.dumps(obj,ensure_ascii=False,allow_nan=False).encode("utf8",errors="strict")
        return obj
    except (ValueError,TypeError,UnicodeError,RecursionError) as exc:
        raise DurableSnapshotError("Stored capture manifest is malformed.") from exc

def _identifier(value):
    return isinstance(value,str) and 0<len(value.encode("utf8"))<=63 and "\x00" not in value

def _aware_timestamp(value):
    if not isinstance(value,str) or not 1<=len(value)<=64: raise ValueError
    result=datetime.fromisoformat(value.replace("Z","+00:00"))
    if result.tzinfo is None or result.utcoffset() is None: raise ValueError
    return result.astimezone(timezone.utc)

def _bound(value,kind):
    if value is None: return None
    if not isinstance(value,str) or not 1<=len(value)<=64: raise ValueError
    if kind=="date": return date.fromisoformat(value)
    if kind=="timestamp with time zone": return _aware_timestamp(value)
    if kind=="timestamp without time zone":
        result=datetime.fromisoformat(value)
        if result.tzinfo is not None: raise ValueError
        return result
    raise ValueError

def _snapshot_identity(value):
    # PostgreSQL txid_current_snapshot() textual xmin:xmax:xip_list.
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,20}:[0-9]{1,20}:(?:[0-9]{1,20}(?:,[0-9]{1,20})*)?",value):
        raise ValueError
    left,right,active=value.split(":")
    lower,upper=int(left),int(right)
    ids=[int(x) for x in active.split(",")] if active else []
    if not 0<=lower<=upper<2**64 or any(not lower<=x<upper for x in ids) or ids!=sorted(set(ids)):
        raise ValueError

def _temporal_bounds(entry,columns):
    valid=entry["valid_time"]
    if valid is None: return {}
    if not isinstance(valid,dict) or not isinstance(valid.get("columns"),dict): raise ValueError
    names=valid["columns"]
    if not names or not set(names)<={"valid_from","valid_to"} or set(valid)!={"columns"}|{f"{k}_{edge}" for k in names for edge in ("min","max")}:
        raise ValueError
    result={}
    for label,name in names.items():
        if name not in columns: raise ValueError
        kind=columns[name]["data_type"]
        if kind not in ("date","timestamp with time zone","timestamp without time zone"): raise ValueError
        low,high=(_bound(valid[f"{label}_{edge}"],kind) for edge in ("min","max"))
        if (low is None)!=(high is None) or (low is not None and low>high):raise ValueError
        result[label]=(name,low,high)
    return result

@dataclass(frozen=True)
class Prepared:
    manifest_key: str
    content_hash: str
    total_bytes: int
    body_by_key: dict[str,bytes]

def prepare_snapshot(workspace_id: UUID, source_id: UUID, manifest_body: bytes, table_bodies: dict[str,bytes]) -> Prepared:
    """Validate generated typed Parquet footer and exact manifest/object bindings."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    import pyarrow.compute as pc
    if not isinstance(manifest_body,bytes) or not 0<len(manifest_body)<=MAX_MANIFEST or not isinstance(table_bodies,dict) or not 1<=len(table_bodies)<=MAX_TABLES:
        raise DurableSnapshotError("Capture exceeds small durable snapshot limits.")
    manifest=_strict_json(manifest_body)
    try:
        if type(manifest["format_version"]) is not int or manifest["format_version"]!=2 or manifest["consistency_level"]!="postgresql_repeatable_read" or manifest["source_id"]!=str(source_id):
            raise ValueError
        _aware_timestamp(manifest["source_snapshot_at"])
        _aware_timestamp(manifest["captured_at"])
        _snapshot_identity(manifest["source_snapshot"])
        attempt=UUID(manifest["attempt_id"])
        if str(attempt)!=manifest["attempt_id"]: raise ValueError
        entries=manifest["tables"]
        if not isinstance(entries,list) or len(entries)!=len(table_bodies) or not _integer(manifest["row_count"]) or not _integer(manifest["byte_size"]):
            raise ValueError
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError) as exc:
        raise DurableSnapshotError("Capture manifest identity is invalid.") from exc
    prefix=f"workspaces/{workspace_id}/a/{attempt}"
    manifest_key=f"{prefix}/manifest.json"
    bodies={manifest_key:manifest_body}
    rows=data_bytes=decoded_bytes=actual_decoded=0
    names=set()
    for index,entry in enumerate(entries):
        key=f"{prefix}/tables/{index}.parquet"
        try:
            schema,table=entry["schema"],entry["table"]
            if not _identifier(schema) or not isinstance(table,str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}",table) or table.lower() in names:
                raise ValueError
            names.add(table.lower())
            body=table_bodies[key];obj=entry["object"]
            if not isinstance(body,bytes) or not 0<len(body)<=MAX_OBJECT or obj["key"]!=key or not _integer(obj["bytes"]) or obj["bytes"]!=len(body) or obj["sha256"]!=sha(body) or not _integer(entry["row_count"]):
                raise ValueError
            if len(body)<12 or body[:4]!=b"PAR1" or body[-4:]!=b"PAR1" or not 0<int.from_bytes(body[-8:-4],"little")<=min(MAX_MANIFEST,len(body)-8):
                raise ValueError
            columns=entry["columns"]
            if not isinstance(columns,list) or not 1<=len(columns)<=MAX_COLUMNS:
                raise ValueError
            column_names=[]
            for column in columns:
                if set(column)!={"column_name","data_type","udt_name","is_nullable","numeric_precision","numeric_scale"}: raise ValueError
                dtype,udt=column["data_type"],column["udt_name"]
                if not isinstance(dtype,str) or not isinstance(udt,str) or _TYPE_MAP.get(udt,udt)!=dtype:raise ValueError
                name=column["column_name"]
                if not isinstance(name,str) or not name or len(name.encode("utf8"))>63 or "\x00" in name or column["is_nullable"] not in {"YES","NO"}:
                    raise ValueError
                column_names.append(name.lower())
                for field in ("numeric_precision","numeric_scale"):
                    if column.get(field) is not None and not _integer(column[field]): raise ValueError
            if len(set(column_names))!=len(column_names): raise ValueError
            columnmap={column["column_name"]:column for column in columns}
            pk=entry["primary_key"]
            if (not isinstance(pk,list) or any(not isinstance(x,str) or x not in columnmap or columnmap[x]["is_nullable"]!="NO" for x in pk)
                or len(pk)!=len(set(pk))):raise ValueError
            fks=entry["foreign_keys"]
            if not isinstance(fks,list) or len(fks)>MAX_COLUMNS*MAX_COLUMNS:raise ValueError
            for fk in fks:
                if (not isinstance(fk,dict) or set(fk)!={"column_name","foreign_table_schema","foreign_table_name","foreign_column_name"}
                    or fk["column_name"] not in columnmap
                    or any(not _identifier(fk[k]) for k in ("foreign_table_schema","foreign_table_name","foreign_column_name"))):
                    raise ValueError
            temporal=_temporal_bounds(entry,columnmap)
            expected=PostgresSnapshotCapture._arrow_schema(columns)
            file=pq.ParquetFile(io.BytesIO(body),thrift_string_size_limit=MAX_MANIFEST,thrift_container_size_limit=MAX_MANIFEST)
            if (not file.schema_arrow.equals(expected,check_metadata=True) or entry["arrow_schema"]!=str(expected)
                or file.metadata.num_rows!=entry["row_count"] or file.metadata.num_row_groups>128):
                raise ValueError
            groups=[file.metadata.row_group(i).total_byte_size for i in range(file.metadata.num_row_groups)]
            if any(not _integer(size) for size in groups): raise ValueError
            decoded_bytes+=sum(groups)
            rows+=entry["row_count"];data_bytes+=len(body)
            if rows>MAX_ROWS or decoded_bytes>MAX_DECODED_BYTES or data_bytes+len(manifest_body)>MAX_SNAPSHOT:
                raise ValueError
            # Decode every page, not just footer metadata. The admitted raw
            # objects and declared row-group budget are preflight-capped;
            # batchwise decoded logical bytes are independently bounded.
            decoded_rows=0
            keys=set()
            key_payload_bytes=0
            observed={label:[None,None] for label in temporal}
            for batch in file.iter_batches(batch_size=256,use_threads=False):
                batch.validate(full=True)
                actual_decoded+=batch.nbytes
                decoded_rows+=batch.num_rows
                if actual_decoded>MAX_DECODED_BYTES or decoded_rows>entry["row_count"]: raise ValueError
                for field,col in zip(expected,batch.columns):
                    if not field.nullable and col.null_count: raise ValueError
                if pk:
                    values=[batch.column(expected.get_field_index(name)).to_pylist() for name in pk]
                    for row_key in zip(*values):
                        # PG orders float NaN as equal, whereas Python NaN
                        # is unequal to itself. Abstain from all nonfinite
                        # numeric keys rather than silently bless duplicates.
                        if any(x is None or (isinstance(x,float) and not math.isfinite(x))
                               or (isinstance(x,Decimal) and not x.is_finite()) for x in row_key):
                            raise ValueError
                        if row_key in keys: raise ValueError
                        key_payload_bytes+=sys.getsizeof(row_key)+sum(sys.getsizeof(x) for x in row_key)
                        if key_payload_bytes+sys.getsizeof(keys)>MAX_KEY_MEMORY:raise ValueError
                        keys.add(row_key)
                        if key_payload_bytes+sys.getsizeof(keys)>MAX_KEY_MEMORY:raise ValueError
                for label,(name,_,_) in temporal.items():
                    mm=pc.min_max(batch.column(expected.get_field_index(name))).as_py()
                    if mm and mm["min"] is not None:
                        prev=observed[label]
                        prev[0]=min(prev[0],mm["min"]) if prev[0] is not None else mm["min"]
                        prev[1]=max(prev[1],mm["max"]) if prev[1] is not None else mm["max"]
            if decoded_rows!=entry["row_count"]:raise ValueError
            for label,(_,low,high) in temporal.items():
                if observed[label]!=[low,high]: raise ValueError
        except Exception as exc:
            # No raw catalog, driver, or payload text in returned errors.
            raise DurableSnapshotError("Capture object, typed schema, row count or bounded Parquet footer is invalid.") from exc
        bodies[key]=body
    if set(bodies)-{manifest_key}!=set(table_bodies) or rows!=manifest["row_count"] or data_bytes!=manifest["byte_size"]:
        raise DurableSnapshotError("Capture manifest totals do not reconcile.")
    return Prepared(manifest_key,sha(manifest_body),data_bytes+len(manifest_body),bodies)

def _validate_selection(entries,configured_tables):
    """Bind table identity AND each valid-time role/column to authorized selection."""
    if not isinstance(entries,list) or len(entries)!=len(configured_tables):
        raise DurableSnapshotError("Capture table inventory does not match authorized selection.")
    for entry,table in zip(entries,configured_tables):
        expected={label:column for label,column in (
            ("valid_from",table.valid_from_column),("valid_to",table.valid_to_column)) if column}
        if not isinstance(entry,dict) or (entry.get("schema"),entry.get("table"))!=(table.schema,table.table):
            raise DurableSnapshotError("Captured table identities do not match authorized selection.")
        actual=entry.get("valid_time")
        if expected:
            if not isinstance(actual,dict) or actual.get("columns")!=expected:
                raise DurableSnapshotError("Captured valid-time roles do not match authorized selection.")
        elif actual is not None:
            raise DurableSnapshotError("Capture includes unauthorized valid-time roles.")

def staged_snapshot(store,workspace_id:UUID,source_id:UUID,snapshot,configured_tables) -> Prepared:
    """Read only capture-generated staged files, after size preflight."""
    metadata=store.inspect(workspace_id,snapshot.manifest_key)
    if not 0<metadata.size_bytes<=MAX_MANIFEST:
        raise DurableSnapshotError("Capture manifest exceeds durable limits.")
    body=store.read(workspace_id,snapshot.manifest_key)
    manifest=_strict_json(body)
    prefix=f"workspaces/{workspace_id}/a/{snapshot.attempt_id}"
    if snapshot.manifest_key!=f"{prefix}/manifest.json" or sha(body)!=snapshot.content_hash:
        raise DurableSnapshotError("Capture manifest identity is invalid.")
    entries=manifest.get("tables")
    if not isinstance(entries,list) or not 1<=len(entries)<=MAX_TABLES:
        raise DurableSnapshotError("Capture table inventory is invalid.")
    _validate_selection(entries,configured_tables)
    tables={}
    total=len(body)
    for index,entry in enumerate(entries):
        key=f"{prefix}/tables/{index}.parquet"
        info=store.inspect(workspace_id,key)
        total+=info.size_bytes
        if not 0<info.size_bytes<=MAX_OBJECT or total>MAX_SNAPSHOT:
            raise DurableSnapshotError("Capture exceeds small durable snapshot limits.")
        tables[key]=store.read(workspace_id,key)
    prepared=prepare_snapshot(workspace_id,source_id,body,tables)
    if prepared.content_hash!=snapshot.content_hash:
        raise DurableSnapshotError("Capture manifest hash is invalid.")
    return prepared

def _bind_version(version:DatasetVersion,prepared:Prepared) -> None:
    manifest=_strict_json(prepared.body_by_key[prepared.manifest_key])
    if (version.manifest_uri!=prepared.manifest_key or version.content_hash!=prepared.content_hash
        or version.byte_size!=manifest["byte_size"] or version.row_count!=manifest["row_count"]
        or version.schema_json!={"tables":manifest["tables"]}
        or version.consistency_level!=manifest["consistency_level"]
        or version.source_snapshot_at is None
        or version.source_snapshot_at.tzinfo is None
        or version.source_snapshot_at.astimezone(timezone.utc)!=_aware_timestamp(manifest["source_snapshot_at"])
        or version.temporal_summary!={"source_snapshot":"postgresql_mvcc","tables":[
            {"schema":item["schema"],"table":item["table"],"valid_time":item["valid_time"]} for item in manifest["tables"]]}):
        raise DurableSnapshotError("Durable snapshot evidence does not match its DatasetVersion.")

async def publish_objects(db,workspace_id:UUID,version:DatasetVersion,prepared:Prepared) -> None:
    """Call after version insertion and authoritative queue fence, never commit here."""
    # Revalidate the internal prepared object at publication boundary.
    manifest_body=prepared.body_by_key.get(prepared.manifest_key)
    checked=prepare_snapshot(workspace_id,version.source_id,manifest_body,
        {key:body for key,body in prepared.body_by_key.items() if key!=prepared.manifest_key})
    if checked!=prepared: raise DurableSnapshotError("Durable prepared bytes are inconsistent.")
    _bind_version(version,prepared)
    if version.storage_backend!=BACKEND or not version.capture_job_id:
        raise DurableSnapshotError("Durable capture publication is not bound to a job.")
    for scope,hard_limit in (("global",MAX_GLOBAL),(f"workspace:{workspace_id}",MAX_WORKSPACE)):
        changed=await db.execute(update(SnapshotByteQuota).where(
            SnapshotByteQuota.scope==scope,SnapshotByteQuota.limit_bytes<=hard_limit,
            SnapshotByteQuota.used_bytes+prepared.total_bytes<=SnapshotByteQuota.limit_bytes,
        ).values(used_bytes=SnapshotByteQuota.used_bytes+prepared.total_bytes))
        if changed.rowcount!=1:
            raise DurableSnapshotError("Small durable snapshot capacity unavailable; no new history was published.")
    db.add_all([SnapshotByteObject(workspace_id=workspace_id,dataset_version_id=version.id,
        object_key=key,body=body,sha256=sha(body),byte_size=len(body)) for key,body in prepared.body_by_key.items()])
    await db.flush()

async def load_objects(db,workspace_id:UUID,version:DatasetVersion) -> Prepared:
    source=(await db.execute(select(MetricSource).where(MetricSource.id==version.source_id,MetricSource.workspace_id==workspace_id))).scalars().first()
    if not source or version.storage_backend!=BACKEND or version.status!="ready":
        raise DurableSnapshotError("Durable snapshot unavailable.")
    condition=(SnapshotByteObject.workspace_id==workspace_id,SnapshotByteObject.dataset_version_id==version.id)
    refs=(await db.execute(select(SnapshotByteObject.object_key,SnapshotByteObject.byte_size,SnapshotByteObject.sha256).where(*condition).limit(MAX_TABLES+2))).all()
    if not 2<=len(refs)<=MAX_TABLES+1 or any(not _integer(size) or not 0<size<=MAX_OBJECT for _,size,_ in refs) or sum(size for _,size,_ in refs)>MAX_SNAPSHOT:
        raise DurableSnapshotError("Durable snapshot object inventory is unavailable or invalid.")
    bodies={}
    for key,size,digest in refs:
        body=(await db.execute(select(SnapshotByteObject.body).where(*condition,SnapshotByteObject.object_key==key))).scalar_one_or_none()
        if not isinstance(body,bytes) or len(body)!=size or sha(body)!=digest:
            raise DurableSnapshotError("Durable snapshot object bytes do not match evidence.")
        bodies[key]=body
    manifest=bodies.pop(version.manifest_uri,None)
    prepared=prepare_snapshot(workspace_id,source.id,manifest,bodies)
    _bind_version(version,prepared)
    try:
        configured=[CaptureTable(**entry) for entry in source.capture_config["tables"]]
        _validate_selection(_strict_json(manifest)["tables"],configured)
    except (KeyError,TypeError,ValueError) as exc:
        raise DurableSnapshotError("Retained capture selection does not match authorized source.") from exc
    job=await db.get(DurableJob,version.capture_job_id) if version.capture_job_id else None
    expected_result={"dataset_version_id":str(version.id),"row_count":version.row_count,
        "byte_size":version.byte_size,"storage_backend":BACKEND,"manifest_sha256":version.content_hash}
    if (job is None or job.workspace_id!=workspace_id or job.job_type!="SNAPSHOT_CAPTURE"
        or job.status!="SUCCEEDED" or job.attempt_count!=1
        or not isinstance(job.input_payload,dict) or job.input_payload.get("source_id")!=str(source.id)
        or job.input_payload.get("durable_small_store") is not True or job.result_reference!=expected_result):
        raise DurableSnapshotError("Durable snapshot capture job provenance is missing or inconsistent.")
    return prepared

class ReadOnlyDurableStore:
    """Authorized version-local in-memory read view for existing bounded materializers."""
    def __init__(self,workspace_id:UUID,prepared:Prepared):
        self.workspace_id=workspace_id
        self.prepared=prepared
    def read(self,workspace_id:UUID,key:str) -> bytes:
        if workspace_id!=self.workspace_id or key not in self.prepared.body_by_key:
            raise DurableSnapshotError("Durable object unavailable.")
        return self.prepared.body_by_key[key]
    def read_manifest(self,workspace_id,key):
        return _strict_json(self.read(workspace_id,key))

def archive_objects(workspace_id,version,prepared):
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_STORED) as archive:
        for key,body in prepared.body_by_key.items():
            archive.writestr(key,body)
        archive.writestr("metrictrace-backup.json",json.dumps({
            "schema":"metrictrace-durable-snapshot-backup/1","workspace_id":str(workspace_id),
            "source_id":str(version.source_id),"dataset_version_id":str(version.id),"manifest_sha256":prepared.content_hash,
            "objects":[{"key":key,"bytes":len(body),"sha256":sha(body)} for key,body in prepared.body_by_key.items()],
            "scope":"Exact retained snapshot objects only; not a complete DB backup or restore operation.",
        },sort_keys=True,separators=(",",":")))
    return output.getvalue()
