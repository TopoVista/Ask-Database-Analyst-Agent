"""Identical bytes, independent observations and tenant custody."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
from uuid import UUID
import zipfile

import pyarrow.parquet as pq

from app.config import get_settings
from app.models.database import get_sessionmaker
from app.models.metrictrace import DatasetVersion, MetricSource, Workspace
from app.services.metrictrace_service import MetricTraceService


async def test_two_owners_same_demo_bytes_and_isolated_custody(client):
    owner_a = {}  # The auth-bypass fixture uses a distinct default principal.
    owner_b = {"Authorization": "Bearer synthetic-b-hash-test"}
    endpoint = "/api/v1/metrictrace/demo"
    a = await client.post(endpoint, headers=owner_a)
    b = await client.post(endpoint, headers=owner_b)
    assert a.status_code == b.status_code == 200
    a, b = a.json(), b.json()
    assert a["workspace_id"] != b["workspace_id"]
    assert a["replay_id"] != b["replay_id"]
    assert a["status"] == b["status"] == "completed"
    assert a["attribution"] == b["attribution"]
    assert a["attribution"]["total_change"] == "-600000"
    expected = {
        "old_data_old_definition": "2400000",
        "old_data_new_definition": "2100000",
        "new_data_old_definition": "2220000",
        "new_data_new_definition": "1800000",
    }
    for result, owner in [(a, owner_a), (b, owner_b)]:
        assert {c["label"]: c["result_inr"] for c in result["cells"]} == expected
        again = await client.post(endpoint, headers=owner)
        assert again.status_code == 200
        assert again.json()["inputs"] == result["inputs"]  # sequential retry reuses captures
        assert again.json()["workspace_id"] == result["workspace_id"]

    root = Path(get_settings().historical_storage_dir)
    async with get_sessionmaker()() as db:
        av = await db.get(DatasetVersion, UUID(a["inputs"]["old_dataset_version"]))
        bv = await db.get(DatasetVersion, UUID(b["inputs"]["old_dataset_version"]))
        an = await db.get(DatasetVersion, UUID(a["inputs"]["new_dataset_version"]))
        bn = await db.get(DatasetVersion, UUID(b["inputs"]["new_dataset_version"]))
        for va, vb in [(av, bv), (an, bn)]:
            assert va.id != vb.id and va.source_id != vb.source_id
            assert va.manifest_uri != vb.manifest_uri
            assert va.content_hash == vb.content_hash
            assert (root / va.manifest_uri).read_bytes() == (root / vb.manifest_uri).read_bytes()
            assert hashlib.sha256((root / va.manifest_uri).read_bytes()).hexdigest() == va.content_hash
        assert an.parent_version_id == av.id and bn.parent_version_id == bv.id
        assert av.content_hash != an.content_hash
        for version, own, other, result, foreign in [
            (av, owner_a, owner_b, a, b), (bv, owner_b, owner_a, b, a)
        ]:
            source_url = f"/api/v1/metrictrace/sources/{version.source_id}/versions"
            own_query = f"?workspace_id={result['workspace_id']}"
            foreign_query = f"?workspace_id={foreign['workspace_id']}"
            own_list = await client.get(source_url + own_query, headers=own)
            assert own_list.status_code == 200
            assert len(own_list.json()["versions"]) == 2
            assert (await client.get(source_url + own_query, headers=other)).status_code == 404
            assert (await client.get(source_url + foreign_query, headers=other)).status_code == 404
            backup = source_url + f"/{version.id}/backup"
            allowed = await client.get(backup + own_query, headers=own)
            assert allowed.status_code == 200
            with zipfile.ZipFile(io.BytesIO(allowed.content)) as archive:
                assert archive.read(version.manifest_uri) == (root / version.manifest_uri).read_bytes()
            assert (await client.get(backup + own_query, headers=other)).status_code == 404

        # Identical consecutive captures represent two chronology observations.
        # Fresh capture (not a repeated request ID) must not overwrite or reuse.
        original_bytes = (root / av.manifest_uri).read_bytes()
        source = await db.get(MetricSource, av.source_id)
        workspace = await db.get(Workspace, source.workspace_id)
        records = pq.read_table(root / av.manifest_uri.replace("manifest.json", "data.parquet")).to_pylist()
        repeated = await MetricTraceService(db).capture_records(workspace, source, records, av.id)
        assert repeated.id != av.id
        assert repeated.parent_version_id == av.id
        assert repeated.content_hash == av.content_hash
        assert repeated.manifest_uri != av.manifest_uri
        assert (root / av.manifest_uri).read_bytes() == original_bytes
        assert (root / repeated.manifest_uri).read_bytes() == original_bytes
        await db.commit()
