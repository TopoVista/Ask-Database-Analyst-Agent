"""Tests for dataset ingestion, profiling, and the datasets API."""

from __future__ import annotations

import io

import pytest


CSV_CONTENT = (
    b"order_id,customer_name,order_date,amount,region\n"
    b"1,Alice,2026-01-05,120.5,west\n"
    b"2,Bob,2026-01-06,80.0,east\n"
    b"3,carol@ex.com,2026-01-07,,west\n"
    b"4,Dan,2026-02-01,220.25,east\n"
    b"5,Eve,2026-02-03,95.0,west\n"
)


def _csv_file(name="sales.csv"):
    return {"file": (name, io.BytesIO(CSV_CONTENT), "text/csv")}


@pytest.mark.asyncio
async def test_upload_and_list_datasets(client):
    resp = await client.post("/api/v1/datasets", files=_csv_file())
    assert resp.status_code == 201
    data = resp.json()
    assert data["filename"] == "sales.csv"
    assert data["row_count"] == 5
    assert data["column_count"] == 5
    descriptor = data["descriptor"]
    assert descriptor["table_name"] == "sales"
    # Semantic typing
    semantics = {c["name"]: c["semantic_type"] for c in descriptor["columns"]}
    assert semantics["amount"] == "measure"
    assert semantics["order_date"] == "temporal"
    assert semantics["region"] == "categorical"

    listing = (await client.get("/api/v1/datasets")).json()
    assert listing["total"] == 1
    assert listing["datasets"][0]["id"] == data["id"]


@pytest.mark.asyncio
async def test_upload_rejects_unsupported_type(client):
    resp = await client.post(
        "/api/v1/datasets",
        files={"file": ("evil.exe", io.BytesIO(b"MZ..."), "application/octet-stream")},
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_upload_rejects_empty_csv(client):
    resp = await client.post(
        "/api/v1/datasets",
        files={"file": ("empty.csv", io.BytesIO(b"a,b\n"), "text/csv")},
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_get_dataset_ownership(client):
    created = (await client.post("/api/v1/datasets", files=_csv_file())).json()
    ok = await client.get(f"/api/v1/datasets/{created['id']}")
    assert ok.status_code == 200
    missing = await client.get("/api/v1/datasets/nonexistent")
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_preview_dataset(client):
    created = (await client.post("/api/v1/datasets", files=_csv_file())).json()
    resp = await client.get(f"/api/v1/datasets/{created['id']}/preview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["table_name"] == "sales"
    assert body["columns"] == ["order_id", "customer_name", "order_date", "amount", "region"]
    assert len(body["rows_preview"]) == 5


@pytest.mark.asyncio
async def test_registered_dataset_analysis_is_bounded_and_deterministic(client):
    created = (await client.post("/api/v1/datasets", files=_csv_file())).json()
    schema = await client.post(f"/api/v1/datasets/{created['id']}/analysis", json={"operation": "schema_summary"})
    assert schema.status_code == 200, schema.text
    assert schema.json()["rows"][0]["column"] == "order_id"

    grouped = await client.post(
        f"/api/v1/datasets/{created['id']}/analysis",
        json={"operation": "group_sum", "group_by": "region", "measure": "amount"},
    )
    assert grouped.status_code == 200, grouped.text
    body = grouped.json()
    assert body["rows"] == [{"region": "east", "sum_amount": 300.25}, {"region": "west", "sum_amount": 215.5}]
    assert body["evidence"]["excluded_non_numeric_or_missing_measure_values"] == 1
    assert body["evidence"]["result_limit"] == 100


@pytest.mark.asyncio
async def test_registered_dataset_analysis_rejects_unvalidated_columns_and_operations(client):
    created = (await client.post("/api/v1/datasets", files=_csv_file())).json()
    bad_column = await client.post(
        f"/api/v1/datasets/{created['id']}/analysis",
        json={"operation": "group_count", "group_by": "region; drop table sales"},
    )
    assert bad_column.status_code == 400
    assert "schema" in bad_column.json()["detail"]
    arbitrary = await client.post(
        f"/api/v1/datasets/{created['id']}/analysis",
        json={"operation": "sql", "group_by": "region"},
    )
    assert arbitrary.status_code == 400


@pytest.mark.asyncio
async def test_deep_profile_endpoint(client):
    created = (await client.post("/api/v1/datasets", files=_csv_file())).json()
    resp = await client.post(f"/api/v1/datasets/{created['id']}/profile")
    assert resp.status_code == 200
    descriptor = resp.json()["descriptor"]
    assert descriptor["deep_profiled"] is True
    # Quality report detects the missing amount value
    assert descriptor["quality_report"].get("total_missing", 0) >= 1


@pytest.mark.asyncio
async def test_delete_dataset(client):
    created = (await client.post("/api/v1/datasets", files=_csv_file())).json()
    resp = await client.delete(f"/api/v1/datasets/{created['id']}")
    assert resp.status_code == 204
    listing = (await client.get("/api/v1/datasets")).json()
    assert listing["total"] == 0

@pytest.mark.asyncio
async def test_analysis_owner_scope_and_group_label_collisions(client):
    content = b"row_count,sum_amount,amount\nfirst,(missing),1\nsecond,,2\nfirst,(missing),3\n"
    created = (await client.post("/api/v1/datasets", files={"file": ("collision.csv", io.BytesIO(content), "text/csv")})).json()
    url = f"/api/v1/datasets/{created['id']}/analysis"
    foreign = await client.post(url, json={"operation": "schema_summary"}, headers={"Authorization": "Bearer synthetic-other-owner"})
    assert foreign.status_code == 404
    counted = await client.post(url, json={"operation":"group_count","group_by":"row_count"})
    assert counted.status_code == 200, counted.text
    assert counted.json()["columns"] == ["row_count", "row_count_value"]
    assert counted.json()["rows"] == [{"row_count":"first","row_count_value":2},{"row_count":"second","row_count_value":1}]
    summed = await client.post(url, json={"operation":"group_sum","group_by":"sum_amount","measure":"amount"})
    assert summed.status_code == 200, summed.text
    assert summed.json()["columns"] == ["sum_amount", "sum_amount_value"]
    assert summed.json()["rows"] == [{"sum_amount":"(missing)","sum_amount_value":4.0},{"sum_amount":None,"sum_amount_value":2.0}]


@pytest.mark.asyncio
async def test_analysis_excludes_nonfinite_and_rejects_unrepresentable_sum(client):
    data = b"group,amount\na,0.1\na,0.2\na,NaN\na,inf\na,-inf\na,\na,invalid\n"
    created = (await client.post("/api/v1/datasets", files={"file": ("finite.csv", io.BytesIO(data), "text/csv")})).json()
    response = await client.post(f"/api/v1/datasets/{created['id']}/analysis", json={"operation":"group_sum","group_by":"group","measure":"amount"})
    assert response.status_code == 200, response.text
    assert response.json()["rows"][0]["sum_amount"] == pytest.approx(0.3)
    assert response.json()["evidence"]["excluded_non_numeric_or_missing_measure_values"] == 5
    data = b"group,amount\na,1e308\na,1e308\n"
    created = (await client.post("/api/v1/datasets", files={"file": ("overflow.csv", io.BytesIO(data), "text/csv")})).json()
    response = await client.post(f"/api/v1/datasets/{created['id']}/analysis", json={"operation":"group_sum","group_by":"group","measure":"amount"})
    assert response.status_code == 400
    assert "numeric range" in response.json()["detail"]


@pytest.mark.asyncio
async def test_analysis_reports_truncated_groups_and_rejects_scan_row_cap(client, monkeypatch):
    data = ("group,amount\n" + "".join(f"g{i:03},1\n" for i in range(101))).encode()
    created = (await client.post("/api/v1/datasets", files={"file": ("many.csv", io.BytesIO(data), "text/csv")})).json()
    endpoint = f"/api/v1/datasets/{created['id']}/analysis"
    payload = {"operation":"group_count","group_by":"group"}
    response = await client.post(endpoint, json=payload)
    assert response.status_code == 200, response.text
    evidence = response.json()["evidence"]
    assert evidence["groups_total"] == 101
    assert evidence["groups_returned"] == 100 and evidence["results_truncated"] is True
    from app.services import dataset_service
    monkeypatch.setattr(dataset_service, "MAX_ROWS", 100)
    response = await client.post(endpoint, json=payload)
    assert response.status_code == 400
    assert "100 input rows" in response.json()["detail"]


@pytest.mark.asyncio
async def test_analysis_rejects_unbounded_group_label(client):
    data = ("group,amount\n" + "x"*513 + ",1\n").encode()
    created = (await client.post("/api/v1/datasets", files={"file": ("long.csv", io.BytesIO(data), "text/csv")})).json()
    response = await client.post(f"/api/v1/datasets/{created['id']}/analysis", json={"operation":"group_count","group_by":"group"})
    assert response.status_code == 400
    assert "512-character" in response.json()["detail"]

@pytest.mark.asyncio
async def test_analysis_refuses_stale_registered_row_count(client):
    created = (await client.post("/api/v1/datasets", files=_csv_file())).json()
    from app.models.database import get_sessionmaker
    from app.models.dataset import Dataset
    async with get_sessionmaker()() as db:
        dataset = await db.get(Dataset, created["id"])
        dataset.row_count = 4
        await db.commit()
    response = await client.post(f"/api/v1/datasets/{created['id']}/analysis", json={"operation":"group_count","group_by":"region"})
    assert response.status_code == 400
    assert "registered metadata" in response.json()["detail"]


@pytest.mark.asyncio
async def test_profile_coverage_keeps_original_registered_rows(client):
    content = b"amount,region\n10,west\n20,east\nNaN,west\n,west\nunknown,east\n"
    created = await client.post("/api/v1/datasets", files={"file": ("quality.csv", io.BytesIO(content), "text/csv")})
    assert created.status_code == 201, created.text
    dataset = created.json()
    original = await client.get(f"/api/v1/datasets/{dataset['id']}/preview")
    assert original.status_code == 200
    assert dataset["descriptor"]["quality_report"]["column_coverage"][0]["finite_numeric_rows"] == 2
    profiled = await client.post(f"/api/v1/datasets/{dataset['id']}/profile")
    assert profiled.status_code == 200, profiled.text
    amount = profiled.json()["descriptor"]["statistics"]["numeric_summary"]["amount"]
    assert amount["numeric_rows"] == 2 and amount["rows_excluded"] == 3
    after = await client.get(f"/api/v1/datasets/{dataset['id']}/preview")
    assert after.status_code == 200 and after.json() == original.json()


@pytest.mark.asyncio
async def test_missing_data_impact_is_read_only_and_deep_patterns_reconcile(client):
    content = b"id,due,cost\n1,,\n2,today,0\n3,,NaN\n4,today,2\n5,,\n"
    created = await client.post("/api/v1/datasets", files={"file": ("missing.csv", io.BytesIO(content), "text/csv")})
    assert created.status_code == 201, created.text
    dataset = created.json()
    fast = dataset["descriptor"]["quality_report"]["missing_data_impact"]
    assert fast["rows_complete"] == 2 and fast["rows_with_missing"] == 3
    assert fast["total_missing_cells"] == 5
    assert fast["complete_case_excluded_pct"] == 60
    assert fast["pattern_analysis"] is None
    before = await client.get(f"/api/v1/datasets/{dataset['id']}/preview")
    profiled = await client.post(f"/api/v1/datasets/{dataset['id']}/profile")
    assert profiled.status_code == 200, profiled.text
    deep = profiled.json()["descriptor"]["quality_report"]["missing_data_impact"]
    assert deep["source_modified"] is False
    assert deep["rows_complete"] == fast["rows_complete"]
    assert deep["pattern_analysis"]["patterns"][0] == {"missing_columns":["due","cost"],"rows":2}
    after = await client.get(f"/api/v1/datasets/{dataset['id']}/preview")
    assert before.status_code == after.status_code == 200
    assert before.json() == after.json()
