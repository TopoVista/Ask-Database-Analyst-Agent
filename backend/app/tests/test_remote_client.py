from __future__ import annotations

import json

from metrictrace_sdk.client import MetricTraceClient, RemoteMetricTraceError
from metrictrace_sdk.cli import main
from metrictrace_sdk.models import CdcIngestRequest, IncidentTransitionRequest, StaticLineageRequest


def test_public_sdk_exports_static_lineage_types():
    from metrictrace_sdk import CdcIngestRequest as PublicCdcRequest
    from metrictrace_sdk import DataSourceSummary as PublicDataSourceSummary
    from metrictrace_sdk import StaticLineageRequest as PublicRequest
    from metrictrace_sdk import StaticLineageResult

    assert PublicRequest is StaticLineageRequest
    assert PublicCdcRequest is CdcIngestRequest
    assert PublicDataSourceSummary.__name__ == "DataSourceSummary"
    assert StaticLineageResult(lineage={"source_tables": []}).lineage == {"source_tables": []}


def test_remote_client_sends_typed_static_lineage_request(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"lineage": {"source_tables": ["orders"]}}

    monkeypatch.setattr(client, "_request", request)
    result = client.inspect_static_lineage(
        StaticLineageRequest("workspace-id", "SELECT * FROM orders", ["orders"])
    )

    assert result.lineage["source_tables"] == ["orders"]
    assert captured == {
        "method": "POST",
        "path": "/api/v1/metrictrace/lineage/inspect",
        "json": {"workspace_id": "workspace-id", "sql": "SELECT * FROM orders", "tables": ["orders"]},
    }


def test_remote_client_lists_persisted_lineage_snapshots(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"snapshots": [{"id": "snapshot-1"}]}

    monkeypatch.setattr(client, "_request", request)
    assert client.list_lineage_snapshots("workspace with space", "definition/1", "version/1") == [
        {"id": "snapshot-1"}
    ]
    assert captured == {
        "method": "GET",
        "path": "/api/v1/metrictrace/lineage/snapshots?workspace_id=workspace%20with%20space&definition_id=definition%2F1&dataset_version_id=version%2F1",
        "json": None,
    }


def test_remote_client_reads_one_persisted_lineage_graph(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"scope": "persisted_version_bound_static_lineage", "nodes": [], "edges": []}

    monkeypatch.setattr(client, "_request", request)
    assert client.get_lineage_graph("workspace with space", definition_id="definition/1")["nodes"] == []
    assert captured == {
        "method": "GET",
        "path": "/api/v1/metrictrace/lineage/graph?workspace_id=workspace%20with%20space&definition_id=definition%2F1",
        "json": None,
    }


def test_remote_client_lists_workspace_scoped_sources_and_versions(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = []

    def request(method, path, json=None):
        captured.append({"method": method, "path": path, "json": json})
        if path.startswith("/api/v1/metrictrace/sources?"):
            return {"sources": [{"id": "source-1"}]}
        return {"dataset_versions": [{"id": "version-1"}]}

    monkeypatch.setattr(client, "_request", request)

    assert client.list_data_sources("workspace with space") == [{"id": "source-1"}]
    assert client.list_dataset_versions("workspace with space") == [{"id": "version-1"}]
    assert captured == [
        {
            "method": "GET",
            "path": "/api/v1/metrictrace/sources?workspace_id=workspace%20with%20space",
            "json": None,
        },
        {
            "method": "GET",
            "path": "/api/v1/metrictrace/replay-options?workspace_id=workspace%20with%20space",
            "json": None,
        },
    ]


def test_remote_client_lists_bounded_metric_observations(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"observations": [{"id": "observation-1", "status": "completed"}]}

    monkeypatch.setattr(client, "_request", request)
    assert client.list_metric_observations("workspace with space", "definition/1", 2) == [
        {"id": "observation-1", "status": "completed"}
    ]
    assert captured == {
        "method": "GET",
        "path": "/api/v1/metrictrace/observations?workspace_id=workspace%20with%20space&definition_id=definition%2F1&limit=2",
        "json": None,
    }


def test_remote_client_manages_explicit_observation_schedules(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = []

    def request(method, path, json=None):
        captured.append({"method": method, "path": path, "json": json})
        if method == "GET":
            return {"schedules": [{"id": "schedule-1", "is_active": True}]}
        return {"id": "schedule-1", "is_active": method == "POST"}

    monkeypatch.setattr(client, "_request", request)
    assert client.create_metric_observation_schedule("workspace 1", "definition/1", "source 1", 300)["is_active"]
    assert client.list_metric_observation_schedules("workspace 1") == [{"id": "schedule-1", "is_active": True}]
    assert client.deactivate_metric_observation_schedule("workspace 1", "schedule/1")["is_active"] is False
    assert captured == [
        {
            "method": "POST",
            "path": "/api/v1/metrictrace/observation-schedules",
            "json": {
                "workspace_id": "workspace 1",
                "definition_id": "definition/1",
                "source_id": "source 1",
                "interval_seconds": 300,
            },
        },
        {
            "method": "GET",
            "path": "/api/v1/metrictrace/observation-schedules?workspace_id=workspace%201",
            "json": None,
        },
        {
            "method": "DELETE",
            "path": "/api/v1/metrictrace/observation-schedules/schedule%2F1?workspace_id=workspace%201",
            "json": None,
        },
    ]


def test_remote_client_reads_workspace_queue_health(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"queue": {"pending_count": 1}, "limitations": []}

    monkeypatch.setattr(client, "_request", request)
    assert client.get_queue_health("workspace with space")["queue"]["pending_count"] == 1
    assert captured == {
        "method": "GET",
        "path": "/api/v1/metrictrace/system-health?workspace_id=workspace%20with%20space",
        "json": None,
    }


def test_remote_client_lists_unique_metrics_from_authorized_definitions(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    monkeypatch.setattr(client, "_request", lambda method, path, json=None: {
        "metric_definitions": [
            {"metric_id": "metric-b", "metric_name": "Beta"},
            {"metric_id": "metric-a", "metric_name": "Alpha"},
            {"metric_id": "metric-a", "metric_name": "Alpha"},
        ]
    })

    assert client.list_metrics("workspace-id") == [
        {"id": "metric-a", "name": "Alpha"},
        {"id": "metric-b", "name": "Beta"},
    ]


def test_remote_client_lists_source_bitemporal_history(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"versions": [{"id": "version-1", "knowledge_recorded_at": "2026-01-01T00:00:00+00:00"}]}

    monkeypatch.setattr(client, "_request", request)

    assert client.list_source_versions(
        "workspace with space", "source/1", "2026-01-01T00:00:00Z", "2025-01-01T00:00:00Z"
    ) == [
        {"id": "version-1", "knowledge_recorded_at": "2026-01-01T00:00:00+00:00"}
    ]
    assert captured == {
        "method": "GET",
        "path": "/api/v1/metrictrace/sources/source%2F1/versions?workspace_id=workspace%20with%20space&known_at=2026-01-01T00%3A00%3A00Z&source_observed_at=2025-01-01T00%3A00%3A00Z",
        "json": None,
    }


def test_remote_client_queues_snapshot_for_authorized_scope(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"job_id": "capture-1", "status": "QUEUED"}

    monkeypatch.setattr(client, "_request", request)

    assert client.capture_snapshot("workspace with space", "source/1") == {
        "job_id": "capture-1",
        "status": "QUEUED",
    }
    assert captured == {
        "method": "POST",
        "path": "/api/v1/metrictrace/sources/source%2F1/captures?workspace_id=workspace%20with%20space",
        "json": None,
    }


def test_remote_client_reads_receipt_investigation(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"investigation": {"status": "VERIFIED"}}

    monkeypatch.setattr(client, "_request", request)
    assert client.get_decision_receipt_investigation("receipt/1") == {
        "investigation": {"status": "VERIFIED"}
    }
    assert captured == {
        "method": "GET",
        "path": "/api/v1/metrictrace/decision-receipts/receipt%2F1/investigation",
        "json": None,
    }


def test_remote_client_builds_receipt_investigation_plan(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"receipt_id": "receipt-1", "plan": {"status": "VERIFIED"}}

    monkeypatch.setattr(client, "_request", request)
    assert client.plan_decision_receipt_investigation("receipt/1", "What changed?") == {
        "receipt_id": "receipt-1", "plan": {"status": "VERIFIED"}
    }
    assert captured == {
        "method": "POST",
        "path": "/api/v1/metrictrace/decision-receipts/receipt%2F1/investigation-plan",
        "json": {"question": "What changed?"},
    }


def test_remote_client_handles_incident_lifecycle_requests(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = []

    def request(method, path, json=None):
        captured.append({"method": method, "path": path, "json": json})
        if method == "GET":
            if path.endswith("/incidents/incident%2F1"):
                return {"incident": {"id": "incident-1", "status": "OPEN"}, "evidence": {}, "linked_evidence": {"state": "NOT_LINKED"}}
            return {"incidents": [{"id": "incident-1", "status": "OPEN"}]}
        return {"id": "incident-1", "status": "ACKNOWLEDGED"}

    monkeypatch.setattr(client, "_request", request)

    assert client.list_incidents("workspace with space") == [{"id": "incident-1", "status": "OPEN"}]
    assert client.transition_incident(
        "incident/1", IncidentTransitionRequest("ACKNOWLEDGED")
    ) == {"id": "incident-1", "status": "ACKNOWLEDGED"}
    assert client.get_incident("incident/1")["linked_evidence"]["state"] == "NOT_LINKED"
    assert captured == [
        {
            "method": "GET",
            "path": "/api/v1/metrictrace/incidents?workspace_id=workspace%20with%20space",
            "json": None,
        },
        {
            "method": "POST",
            "path": "/api/v1/metrictrace/incidents/incident%2F1/transition",
            "json": {"status": "ACKNOWLEDGED"},
        },
        {
            "method": "GET",
            "path": "/api/v1/metrictrace/incidents/incident%2F1",
            "json": None,
        },
    ]


def test_remote_client_handles_incident_notification_targets(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = []

    def request(method, path, json=None):
        captured.append({"method": method, "path": path, "json": json})
        if method == "GET":
            return {"targets": [{"id": "target-1", "plugin_id": "slack", "channel": "#alerts", "is_active": True}]}
        return {"id": "target-1", "plugin_id": "slack", "channel": "#alerts", "is_active": method == "POST"}

    monkeypatch.setattr(client, "_request", request)
    assert client.list_incident_notification_targets("workspace with space")[0]["id"] == "target-1"
    assert client.create_incident_notification_target("workspace with space", "#alerts")["is_active"]
    assert not client.deactivate_incident_notification_target("workspace with space", "target/1")["is_active"]
    assert captured == [
        {"method": "GET", "path": "/api/v1/metrictrace/incident-notification-targets?workspace_id=workspace%20with%20space", "json": None},
        {"method": "POST", "path": "/api/v1/metrictrace/incident-notification-targets", "json": {"workspace_id": "workspace with space", "channel": "#alerts"}},
        {"method": "DELETE", "path": "/api/v1/metrictrace/incident-notification-targets/target%2F1?workspace_id=workspace%20with%20space", "json": None},
    ]


def test_remote_client_reads_bounded_workspace_audit_events(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"events": [{"id": "event-1", "event_type": "incident.created"}]}

    monkeypatch.setattr(client, "_request", request)
    assert client.list_workspace_audit_events("workspace with space", 10)[0]["id"] == "event-1"
    assert captured == {
        "method": "GET",
        "path": "/api/v1/metrictrace/audit-events?workspace_id=workspace%20with%20space&limit=10",
        "json": None,
    }


def test_remote_client_sends_bounded_cdc_events(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"checkpoint_lsn": "0/B", "accepted_count": 1}

    monkeypatch.setattr(client, "_request", request)
    result = client.ingest_cdc_events(
        "source/1",
        CdcIngestRequest(
            "workspace-id",
            [{"event_id": "event-1", "operation": "INSERT", "commit_lsn": "0/B"}],
        ),
    )

    assert result == {"checkpoint_lsn": "0/B", "accepted_count": 1}
    assert captured == {
        "method": "POST",
        "path": "/api/v1/metrictrace/sources/source%2F1/cdc-events",
        "json": {
            "workspace_id": "workspace-id",
            "events": [{"event_id": "event-1", "operation": "INSERT", "commit_lsn": "0/B"}],
        },
    }


def test_remote_client_reads_cdc_checkpoint(monkeypatch):
    client = MetricTraceClient("https://metrictrace.example", "token")
    captured = {}

    def request(method, path, json=None):
        captured.update(method=method, path=path, json=json)
        return {"checkpoint_lsn": "0/B", "accepted_event_count": 1}

    monkeypatch.setattr(client, "_request", request)

    assert client.get_cdc_checkpoint("workspace with space", "source/1") == {
        "checkpoint_lsn": "0/B", "accepted_event_count": 1
    }
    assert captured == {
        "method": "GET",
        "path": "/api/v1/metrictrace/sources/source%2F1/cdc-checkpoint?workspace_id=workspace%20with%20space",
        "json": None,
    }


def test_remote_lineage_cli_uses_typed_client(monkeypatch, capsys):
    class FakeClient:
        def __init__(self, base_url, token):
            assert (base_url, token) == ("https://metrictrace.example", "token")

        def inspect_static_lineage(self, request):
            assert request.workspace_id == "workspace-id"
            assert request.tables == ["orders"]
            return type("Result", (), {"lineage": {"source_tables": ["orders"]}})()

    monkeypatch.setattr("metrictrace_sdk.client.MetricTraceClient", FakeClient)
    assert main([
        "remote-lineage-inspect", "--api-url", "https://metrictrace.example", "--token", "token",
        "--workspace-id", "workspace-id", "--sql", "SELECT * FROM orders", "--tables", "orders",
    ]) == 0
    assert '"source_tables": ["orders"]' in capsys.readouterr().out


def test_remote_lineage_list_cli_uses_typed_client(monkeypatch, capsys):
    class FakeClient:
        def __init__(self, base_url, token):
            assert (base_url, token) == ("https://metrictrace.example", "token")

        def list_lineage_snapshots(self, workspace_id, definition_id, dataset_version_id):
            assert (workspace_id, definition_id, dataset_version_id) == (
                "workspace-id", "definition-id", "version-id"
            )
            return [{"id": "snapshot-id"}]

    monkeypatch.setattr("metrictrace_sdk.client.MetricTraceClient", FakeClient)
    assert main([
        "remote-lineage-list", "--api-url", "https://metrictrace.example", "--token", "token",
        "--workspace-id", "workspace-id", "--definition-id", "definition-id",
        "--dataset-version-id", "version-id",
    ]) == 0
    assert '"snapshots": [{"id": "snapshot-id"}]' in capsys.readouterr().out


def test_remote_cdc_cli_uses_typed_client(monkeypatch, capsys, tmp_path):
    events = tmp_path / "events.json"
    events.write_text('[{"event_id":"event-1","operation":"INSERT","commit_lsn":"0/B"}]')

    class FakeClient:
        def __init__(self, base_url, token):
            assert (base_url, token) == ("https://metrictrace.example", "token")

        def ingest_cdc_events(self, source_id, request):
            assert source_id == "source-id"
            assert request.workspace_id == "workspace-id"
            assert request.events[0]["commit_lsn"] == "0/B"
            return {"checkpoint_lsn": "0/B", "accepted_count": 1}

    monkeypatch.setattr("metrictrace_sdk.client.MetricTraceClient", FakeClient)
    assert main([
        "remote-cdc-ingest", "--api-url", "https://metrictrace.example", "--token", "token",
        "--workspace-id", "workspace-id", "--source-id", "source-id", "--events", str(events),
    ]) == 0
    assert '"checkpoint_lsn": "0/B"' in capsys.readouterr().out


def test_remote_cdc_status_cli_uses_typed_client(monkeypatch, capsys):
    class FakeClient:
        def __init__(self, base_url, token):
            assert (base_url, token) == ("https://metrictrace.example", "token")

        def get_cdc_checkpoint(self, workspace_id, source_id):
            assert (workspace_id, source_id) == ("workspace-id", "source-id")
            return {"checkpoint_lsn": "0/B", "accepted_event_count": 1}

    monkeypatch.setattr("metrictrace_sdk.client.MetricTraceClient", FakeClient)
    assert main([
        "remote-cdc-status", "--api-url", "https://metrictrace.example", "--token", "token",
        "--workspace-id", "workspace-id", "--source-id", "source-id",
    ]) == 0
    assert '"accepted_event_count": 1' in capsys.readouterr().out


def test_source_versions_cli_uses_typed_client(monkeypatch, capsys):
    class FakeClient:
        def __init__(self, base_url, token):
            assert (base_url, token) == ("https://metrictrace.example", "token")

        def list_source_versions(self, workspace_id, source_id, known_at, source_observed_at):
            assert (workspace_id, source_id, known_at, source_observed_at) == (
                "workspace-id", "source-id", "2026-01-01T00:00:00Z", "2025-01-01T00:00:00Z"
            )
            return [{"id": "version-id", "knowledge_recorded_at": "2026-01-01T00:00:00+00:00"}]

    monkeypatch.setattr("metrictrace_sdk.client.MetricTraceClient", FakeClient)
    assert main([
        "source-versions", "--api-url", "https://metrictrace.example", "--token", "token",
        "--workspace-id", "workspace-id", "--source-id", "source-id",
        "--known-at", "2026-01-01T00:00:00Z", "--source-observed-at", "2025-01-01T00:00:00Z",
    ]) == 0
    assert '"dataset_versions": [{"id": "version-id"' in capsys.readouterr().out


def test_remote_cli_returns_stable_remote_error(monkeypatch, capsys):
    class FakeClient:
        def __init__(self, base_url, token):
            pass

        def get_replay(self, replay_id):
            raise RemoteMetricTraceError(503, "remote_error", "Service unavailable")

    monkeypatch.setattr("metrictrace_sdk.client.MetricTraceClient", FakeClient)
    assert main([
        "replay-status", "--api-url", "https://metrictrace.example", "--token", "token",
        "--replay-id", "replay-id",
    ]) == 2
    assert json.loads(capsys.readouterr().out) == {
        "ok": False,
        "error": {"code": "remote_error", "message": "Service unavailable", "status_code": 503},
    }

