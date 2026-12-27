"""Synthetic exercises; no remote database or object-storage access."""
from hashlib import sha256
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models.database import get_sessionmaker
from app.models.dataset import Dataset, DatasetArtifact
from app.services import dataset_service

@pytest.fixture(autouse=True)
def durable_enabled(monkeypatch):
    monkeypatch.setenv("DATASET_DATABASE_ARTIFACTS_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


CSV = b"region,amount\nWest,100\nWest,100\nEast,50\nEast,100\n"


async def upload(client, owner=None, content=CSV):
    headers = {"Authorization": f"Bearer {owner}"} if owner else {}
    return await client.post("/api/v1/datasets", files={"file": ("sales.csv", content, "text/csv")}, headers=headers)


@pytest.mark.asyncio
async def test_restart_restore_preview_profile_analysis_and_delete(client, monkeypatch, tmp_path):
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "first-boot"))
    get_settings.cache_clear()
    uploaded = await upload(client)
    assert uploaded.status_code == 201, uploaded.text
    item = uploaded.json()
    assert item["storage_status"] == "database_backed"
    item_id = item["id"]
    async with get_sessionmaker()() as db:
        stored = await db.get(DatasetArtifact, item_id)
        assert stored.sha256 == sha256(stored.payload).hexdigest()
        assert stored.size_bytes <= 1024 * 1024
        original = stored.payload
    # Delete all ephemeral cache; new process points to a different cache root.
    assert not (tmp_path / "first-boot" / f"{item_id}.db").exists()
    # Simulate unrelated ephemeral cache contents lost on restart.
    import shutil
    (tmp_path / "first-boot").mkdir(exist_ok=True)
    shutil.rmtree(tmp_path / "first-boot")
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "second-boot"))
    get_settings.cache_clear()
    path = tmp_path / "second-boot" / f"{item_id}.db"
    assert not path.exists()
    base = f"/api/v1/datasets/{item_id}"
    denied = await client.get(base + "/preview", headers={"Authorization": "Bearer another-owner"})
    assert denied.status_code == 404
    denied_delete = await client.delete(base, headers={"Authorization": "Bearer another-owner"})
    assert denied_delete.status_code == 404
    assert not path.exists()
    preview = await client.get(base + "/preview")
    assert preview.status_code == 200, preview.text
    assert not path.exists()
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"corrupt local cache")
    grouped = await client.post(base + "/analysis", json={"operation":"group_sum","group_by":"region","measure":"amount"})
    assert grouped.status_code == 200, grouped.text
    assert grouped.json()["rows"] == [{"region": "West", "sum_amount": 200}, {"region": "East", "sum_amount": 150}]
    assert path.read_bytes() == b"corrupt local cache"  # ignored, never repaired/shared
    path.unlink()
    profiled = await client.post(base + "/profile")
    assert profiled.status_code == 200, profiled.text
    assert not path.exists()
    assert (await client.delete(base)).status_code == 204
    assert not path.exists()
    async with get_sessionmaker()() as db:
        assert await db.get(DatasetArtifact, item_id) is None
        assert await db.get(Dataset, item_id) is None


@pytest.mark.asyncio
async def test_corrupt_artifact_fails_closed_and_legacy_not_promoted(client, monkeypatch, tmp_path):
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    get_settings.cache_clear()
    created = (await upload(client)).json()
    item_id = created["id"]
    path = tmp_path / f"{item_id}.db"
    async with get_sessionmaker()() as db:
        artifact = await db.get(DatasetArtifact, item_id)
        # A byte-perfect stale cache must not conceal authoritative DB corruption.
        path.write_bytes(artifact.payload)
        artifact.payload = b"x" + artifact.payload[1:]
        await db.commit()
    response = await client.get(f"/api/v1/datasets/{item_id}/preview")
    assert response.status_code == 410
    assert "integrity" in response.json()["detail"]
    assert path.exists()
    failed_analysis = await client.post(f"/api/v1/datasets/{item_id}/analysis", json={"operation":"schema_summary"})
    assert failed_analysis.status_code == 400 and "integrity" in failed_analysis.json()["detail"]
    path.unlink()
    async with get_sessionmaker()() as db:
        artifact = await db.get(DatasetArtifact, item_id)
        await db.delete(artifact)
        dataset = await db.get(Dataset, item_id)
        dataset.database_backed = False
        await db.commit()
    metadata = await client.get(f"/api/v1/datasets/{item_id}")
    assert metadata.json()["storage_status"] == "local_only"
    response = await client.get(f"/api/v1/datasets/{item_id}/preview")
    assert response.status_code == 410
    assert "re-upload" in response.json()["detail"]


@pytest.mark.asyncio
async def test_owner_and_global_quota_and_reclaim(client, monkeypatch, tmp_path):
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    get_settings.cache_clear()
    first = await upload(client)
    assert first.status_code == 201, first.text
    item_id = first.json()["id"]
    async with get_sessionmaker()() as db:
        size = (await db.get(DatasetArtifact, item_id)).size_bytes
    monkeypatch.setattr(dataset_service, "_ARTIFACT_OWNER_QUOTA_BYTES", size)
    monkeypatch.setattr(dataset_service, "_ARTIFACT_GLOBAL_QUOTA_BYTES", size)
    second = await upload(client)
    assert second.status_code == 400
    assert "quota" in second.json()["detail"]
    other = await upload(client, "another-owner")
    assert other.status_code == 400
    assert "quota" in other.json()["detail"]
    async with get_sessionmaker()() as db:
        count = (await db.execute(select(func.count(DatasetArtifact.dataset_id)))).scalar_one()
        assert count == 1
    assert len(list(tmp_path.glob("*.db"))) == 0  # no durable upload writes shared files
    assert (await client.delete(f"/api/v1/datasets/{item_id}")).status_code == 204
    assert (await upload(client, "another-owner")).status_code == 201


@pytest.mark.asyncio
async def test_normalized_size_rejection_leaves_no_metadata_or_artifact(client, monkeypatch, tmp_path):
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    get_settings.cache_clear()
    monkeypatch.setattr(dataset_service, "_ARTIFACT_MAX_BYTES", 1024)
    response = await upload(client)
    assert response.status_code == 400
    assert "durable upload limit" in response.json()["detail"]
    assert list(tmp_path.glob("*.db")) == []
    async with get_sessionmaker()() as db:
        assert (await db.execute(select(func.count(Dataset.id)))).scalar_one() == 0
        assert (await db.execute(select(func.count(DatasetArtifact.dataset_id)))).scalar_one() == 0


@pytest.mark.asyncio
async def test_disabled_gate_labels_new_local_uploads_and_preserves_existing_durable(client, monkeypatch, tmp_path):
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    get_settings.cache_clear()
    original = (await upload(client)).json()
    assert original["storage_status"] == "database_backed"
    path = tmp_path / f"{original['id']}.db"
    assert not path.exists()
    monkeypatch.setenv("DATASET_DATABASE_ARTIFACTS_ENABLED", "false")
    get_settings.cache_clear()
    local = (await upload(client)).json()
    assert local["storage_status"] == "local_only"
    assert "restart" in local["storage_warning"]
    assert (await client.get(f"/api/v1/datasets/{original['id']}/preview")).status_code == 200
    async with get_sessionmaker()() as db:
        assert await db.get(DatasetArtifact, local["id"]) is None
        assert await db.get(DatasetArtifact, original["id"]) is not None

@pytest.mark.asyncio
async def test_postgres_headroom_guard_static_metadata_and_fail_closed():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    from app.data.ingestion import IngestionError

    db = Mock()
    db.get_bind.return_value = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
    db.execute = AsyncMock(return_value=Mock())
    db.execute.return_value.scalar_one.return_value = 100
    service = dataset_service.DatasetService(db)
    await service._check_postgres_capacity(1)
    assert str(db.execute.call_args.args[0]) == "SELECT pg_database_size(current_database())"
    db.execute.return_value.scalar_one.return_value = dataset_service._ARTIFACT_POSTGRES_DB_CAP_BYTES
    with pytest.raises(IngestionError, match="insufficient"):
        await service._check_postgres_capacity(1)
    db.execute.side_effect = RuntimeError("provider unavailable")
    with pytest.raises(IngestionError, match="could not be verified"):
        await service._check_postgres_capacity(1)


@pytest.mark.asyncio
async def test_private_snapshot_delete_race_and_worker_cancellation(client, monkeypatch, tmp_path):
    import asyncio
    from threading import Event
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    get_settings.cache_clear()
    item_id = (await upload(client)).json()["id"]
    entered, release, cleaned = Event(), Event(), Event()
    paths = []
    actual = dataset_service._readonly_table
    private = dataset_service._private_operation

    def blocked(path, table, limit=None):
        paths.append(path)
        entered.set()
        assert release.wait(5)
        return actual(path, table, limit)

    def observe_cleanup(payload, operation):
        try:
            return private(payload, operation)
        finally:
            cleaned.set()

    monkeypatch.setattr(dataset_service, "_readonly_table", blocked)
    monkeypatch.setattr(dataset_service, "_private_operation", observe_cleanup)

    async def read():
        async with get_sessionmaker()() as db:
            dataset = await db.get(Dataset, item_id)
            return await dataset_service.DatasetService(db).preview_table(dataset)

    running = asyncio.create_task(read())
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        assert paths[0].is_file() and paths[0].parent != tmp_path
        assert not (tmp_path / f"{item_id}.db").exists()
        async with get_sessionmaker()() as db:
            dataset = await db.get(Dataset, item_id)
            await dataset_service.DatasetService(db).delete_dataset(dataset)
        running.cancel()
    finally:
        release.set()
        await asyncio.gather(running, return_exceptions=True)
        assert await asyncio.to_thread(cleaned.wait, 5)
    assert not paths[0].exists() and not paths[0].parent.exists()
    assert (await client.get(f"/api/v1/datasets/{item_id}/preview")).status_code == 404
    async with get_sessionmaker()() as db:
        assert await db.get(DatasetArtifact, item_id) is None


@pytest.mark.asyncio
async def test_cancelled_durable_ingest_and_ambiguous_commit(client, monkeypatch, tmp_path):
    import asyncio
    from threading import Event
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    get_settings.cache_clear()
    actual = dataset_service.ingest_bytes
    entered, release, cleaned = Event(), Event(), Event()
    roots = []
    private = dataset_service._prepare_durable_upload

    def blocked(filename, content, **kwargs):
        roots.append(kwargs["uploads_dir"])
        result = actual(filename, content, **kwargs)
        entered.set()
        assert release.wait(5)
        return result

    def observe_cleanup(*args):
        try:
            return private(*args)
        finally:
            cleaned.set()

    monkeypatch.setattr(dataset_service, "ingest_bytes", blocked)
    monkeypatch.setattr(dataset_service, "_prepare_durable_upload", observe_cleanup)

    async def ingest():
        async with get_sessionmaker()() as db:
            await dataset_service.DatasetService(db).ingest_upload("owner", "sales.csv", CSV)

    task = asyncio.create_task(ingest())
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        task.cancel()
    finally:
        release.set()
        await asyncio.gather(task, return_exceptions=True)
        assert await asyncio.to_thread(cleaned.wait, 5)
    assert all(not root.exists() for root in roots)
    assert list(tmp_path.glob("*.db")) == []
    async with get_sessionmaker()() as db:
        assert (await db.execute(select(func.count(Dataset.id)))).scalar_one() == 0
        original_commit = db.commit
        async def commit_then_timeout():
            await original_commit()
            raise TimeoutError("synthetic response lost after committed transaction")
        monkeypatch.setattr(db, "commit", commit_then_timeout)
        with pytest.raises(TimeoutError):
            await dataset_service.DatasetService(db).ingest_upload("owner", "sales.csv", CSV)
    async with get_sessionmaker()() as db:
        rows = (await db.execute(select(Dataset))).scalars().all()
        assert len(rows) == 1
        assert await db.get(DatasetArtifact, rows[0].id) is not None
        result = await dataset_service.DatasetService(db).preview_table(rows[0])
        assert len(result["rows_preview"]) == 4
    assert list(tmp_path.glob("*.db")) == []
