import io,json
from datetime import date
from types import SimpleNamespace
from uuid import uuid4
import pytest
import pyarrow as pa
import pyarrow.parquet as pq
from app.infrastructure.capture.postgres import CaptureTable,PostgresSnapshotCapture
from app.infrastructure.storage import durable_small as ds

def fixture(values,kind="double precision",udt="float8",with_valid=False):
    workspace,source,attempt=uuid4(),uuid4(),uuid4()
    prefix=f"workspaces/{workspace}/a/{attempt}"
    key=f"{prefix}/tables/0.parquet"
    cols=[{"column_name":"id","data_type":kind,"udt_name":udt,"is_nullable":"NO","numeric_precision":None,"numeric_scale":None}]
    data={"id":values}
    if with_valid:
        cols.append({"column_name":"observed","data_type":"date","udt_name":"date","is_nullable":"NO","numeric_precision":None,"numeric_scale":None})
        data["observed"]=[date(2027,1,1)]*len(values)
    schema=PostgresSnapshotCapture._arrow_schema(cols)
    buf=io.BytesIO();pq.write_table(pa.Table.from_pydict(data,schema=schema),buf)
    body=buf.getvalue()
    entry={"schema":"public","table":"orders","primary_key":["id"],"foreign_keys":[],"columns":cols,
           "arrow_schema":str(schema),"object":{"key":key,"bytes":len(body),"sha256":ds.sha(body)},
           "row_count":len(values),"valid_time":None}
    manifest={"format_version":2,"consistency_level":"postgresql_repeatable_read","captured_at":"2027-01-01T00:00:00Z",
              "source_snapshot_at":"2027-01-01T00:00:00Z","source_snapshot":"1:1:","source_id":str(source),
              "attempt_id":str(attempt),"row_count":len(values),"byte_size":len(body),"tables":[entry]}
    return workspace,source,attempt,manifest,{key:body}

@pytest.mark.parametrize("values",[[float("nan"),float("nan")],[float("nan")],[float("inf")],[-float("inf")],[0.0,-0.0]])
def test_nonfinite_or_duplicate_pk_never_admitted(values):
    w,s,_,m,b=fixture(values)
    with pytest.raises(ds.DurableSnapshotError):ds.prepare_snapshot(w,s,json.dumps(m).encode(),b)

def test_finite_unique_pk_and_memory_budget(monkeypatch):
    w,s,_,m,b=fixture([1.0,2.0])
    assert ds.prepare_snapshot(w,s,json.dumps(m).encode(),b)
    monkeypatch.setattr(ds,"MAX_KEY_MEMORY",64)
    with pytest.raises(ds.DurableSnapshotError):ds.prepare_snapshot(w,s,json.dumps(m).encode(),b)

def test_staged_capture_temporal_selection_is_exact():
    w,s,a,m,b=fixture([1,2],"integer","int4",True)
    key=f"workspaces/{w}/a/{a}/manifest.json"
    def stage(config):
        raw=json.dumps(m).encode();objects={key:raw,**b}
        store=SimpleNamespace(read=lambda _,k:objects[k],inspect=lambda _,k:SimpleNamespace(size_bytes=len(objects[k])))
        snap=SimpleNamespace(manifest_key=key,attempt_id=a,content_hash=ds.sha(raw))
        return ds.staged_snapshot(store,w,s,snap,[config])
    expected=CaptureTable("public","orders",valid_from_column="observed")
    with pytest.raises(ds.DurableSnapshotError):stage(expected)
    m["tables"][0]["valid_time"]={"columns":{"valid_from":"observed"},"valid_from_min":"2027-01-01","valid_from_max":"2027-01-01"}
    assert stage(expected)
    with pytest.raises(ds.DurableSnapshotError):stage(CaptureTable("public","orders",valid_to_column="observed"))
    with pytest.raises(ds.DurableSnapshotError):stage(CaptureTable("public","orders"))
