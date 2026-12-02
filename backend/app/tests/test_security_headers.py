async def test_health_response_has_browser_security_headers(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert len(response.headers["x-request-id"]) == 32


async def test_request_id_is_propagated_when_client_supplies_valid_value(client):
    response = await client.get("/health", headers={"X-Request-ID": "support-case-2026.12"})

    assert response.headers["x-request-id"] == "support-case-2026.12"


async def test_ready_checks_metadata_database(client):
    response = await client.get("/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"

