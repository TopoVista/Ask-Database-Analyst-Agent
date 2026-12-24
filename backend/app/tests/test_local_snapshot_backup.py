from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from uuid import UUID, uuid4
import zipfile

import pytest
from sqlalchemy import select, func
from app.config import get_settings
from app.models.database import get_sessionmaker
from app.models.metrictrace import DatasetVersion, MetricSource, WorkspaceMember, DurableJob
from app.models.user import User
from app.main import app
from app.dependencies import get_current_user
from app.schemas.auth import AuthenticatedUser
from app.infrastructure.storage.local_export import export_local_snapshot, SnapshotExportUnavailable, SnapshotExportTooLarge, MAX_EXPORT_BYTES

def sha(body): return hashlib.sha256(body).hexdigest()

async def test_owner_downloads_exact_retained_fixture_objects_without_recapture(client):
    demo = (await client.post("/api/v1/metrictrace/demo")).json()
    workspace = UUID(demo["workspace_id"])
    version_id = UUID(demo["inputs"]["old_dataset_version"])
    async with get_sessionmaker()() as db:
        v = await db.get(DatasetVersion, version_id)
        source_id = v.source_id
        key = v.manifest_uri
        root = Path(get_settings().historical_storage_dir)
        manifest_file = root / key
        exact_manifest = manifest_file.read_bytes()
        exact_parquet = manifest_file.with_name("data.parquet").read_bytes()
        schema = manifest_file.with_name("schema.json").read_bytes()
        source = await db.get(MetricSource, source_id)
        assert source.source_type == "fixture"
        jobs_before = await db.scalar(select(func.count()).select_from(DurableJob))
    url = f"/api/v1/metrictrace/sources/{source_id}/versions/{version_id}/backup?workspace_id={workspace}"
    response = await client.get(url)
    assert response.status_code==200,response.text[:100]
    assert response.headers["cache-control"]=="no-store"
    assert response.headers["content-type"]=="application/zip"
    assert response.headers["content-disposition"]==f'attachment; filename="metrictrace-snapshot-{version_id}.zip"'
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.read(key)==exact_manifest
        parent=key.rsplit("/",1)[0]
        assert archive.read(parent+"/data.parquet")==exact_parquet
        assert archive.read(parent+"/schema.json")==schema
        index=json.loads(archive.read("metrictrace-backup.json"))
        assert index["manifest_sha256"]==sha(exact_manifest)
        assert len(index["objects"])==3
        for item in index["objects"]:
            assert item["sha256"]==sha(archive.read(item["key"]))
    # Authentication metadata from a later token must not change the retained
    # owner profile, nor provision a user on an otherwise read-only GET.
    async with get_sessionmaker()() as db:
        owner_member=(await db.execute(select(WorkspaceMember).where(WorkspaceMember.workspace_id==workspace))).scalars().first()
        owner=await db.get(User,owner_member.user_id)
        before=(owner.id,owner.clerk_id,owner.email,owner.name,owner.updated_at)
        user_count=await db.scalar(select(func.count()).select_from(User))
    original_override=app.dependency_overrides.get(get_current_user)
    try:
        app.dependency_overrides[get_current_user]=lambda:AuthenticatedUser(clerk_id=before[1],email="changed@example.invalid",name="Changed synthetic name")
        assert (await client.get(url)).status_code==200
        app.dependency_overrides[get_current_user]=lambda:AuthenticatedUser(clerk_id="new-synthetic-user",email="new@example.invalid",name="New synthetic name")
        unknown=await client.get(url)
        assert unknown.status_code==404 and unknown.headers["cache-control"]=="no-store"
    finally:
        if original_override is None:
            app.dependency_overrides.pop(get_current_user,None)
        else:
            app.dependency_overrides[get_current_user]=original_override
    async with get_sessionmaker()() as db:
        owner=await db.get(User,before[0])
        assert (owner.id,owner.clerk_id,owner.email,owner.name,owner.updated_at)==before
        assert await db.scalar(select(func.count()).select_from(User))==user_count
        assert jobs_before == await db.scalar(select(func.count()).select_from(DurableJob))
        v=await db.get(DatasetVersion,version_id)
        original_size=v.byte_size
        v.byte_size=MAX_EXPORT_BYTES+1
        await db.commit()
    oversize=await client.get(url)
    assert oversize.status_code==413
    async with get_sessionmaker()() as db:
        v=await db.get(DatasetVersion,version_id)
        v.byte_size=original_size
        await db.commit()
    other=await client.get(url.replace(str(source_id),str(uuid4())))
    assert other.status_code==404
    # Corrupt only the disposable local fixture, then refuse to send an archive.
    manifest_file.with_name("data.parquet").write_bytes(b"x"*len(exact_parquet))
    corrupt=await client.get(url)
    assert corrupt.status_code==409
    assert corrupt.headers["cache-control"]=="no-store"
    assert "credential" not in corrupt.text
    manifest_file.with_name("data.parquet").write_bytes(exact_parquet)
    async with get_sessionmaker()() as db:
        member=(await db.execute(select(WorkspaceMember).where(WorkspaceMember.workspace_id==workspace))).scalars().first()
        member.role="viewer"
        await db.commit()
    denied=await client.get(url)
    assert denied.status_code==404

def test_exact_postgres_format2_archive_and_missing_corrupt_ref(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    ws,source,version,attempt=uuid4(),uuid4(),uuid4(),uuid4()
    prefix=f"workspaces/{ws}/a/{attempt}"
    manifest_key=f"{prefix}/manifest.json"
    key=f"{prefix}/tables/0.parquet"
    parquet=tmp_path/key
    parquet.parent.mkdir(parents=True)
    pq.write_table(pa.table({"value":[1,2]}),parquet)
    table_bytes=parquet.read_bytes()
    manifest={
        "format_version":2,"source_id":str(source),"attempt_id":str(attempt),
        "row_count":2,"byte_size":len(table_bytes),
        "tables":[{"object":{"key":key,"sha256":sha(table_bytes),"bytes":len(table_bytes)}}],
    }
    def write(m):
        body=json.dumps(m,sort_keys=True,separators=(",",":")).encode()
        (tmp_path/manifest_key).write_bytes(body)
        return sha(body)
    digest=write(manifest)
    def export(digest=digest,byte_size=len(table_bytes),uri=manifest_key):
        return export_local_snapshot(str(tmp_path),ws,source,version,"postgresql",uri,digest,byte_size,2)
    with zipfile.ZipFile(io.BytesIO(export())) as archive:
        assert archive.read(manifest_key)==(tmp_path/manifest_key).read_bytes()
        assert archive.read(key)==table_bytes
    with pytest.raises(SnapshotExportTooLarge):
        export(byte_size=MAX_EXPORT_BYTES+1)
    with pytest.raises(SnapshotExportUnavailable):
        export(uri="../manifest.json")
    manifest["tables"][0]["object"]["key"]=f"workspaces/{uuid4()}/a/{attempt}/tables/0.parquet"
    bad_digest=write(manifest)
    with pytest.raises(SnapshotExportUnavailable):
        export(digest=bad_digest)
    manifest["tables"][0]["object"]["key"]=key
    write(manifest)
    parquet.unlink()
    with pytest.raises(SnapshotExportUnavailable):
        export()
