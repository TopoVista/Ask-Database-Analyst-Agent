from __future__ import annotations

from typing import Any, cast
from urllib.parse import quote

from metrictrace_sdk.models import (
    CdcIngestRequest,
    CdcCheckpointStatus,
    DataSourceSummary,
    DatasetVersionSummary,
    FourWayReplayRequest,
    IncidentDetail,
    IncidentNotificationTargetSummary,
    IncidentTransitionRequest,
    IncidentSummary,
    LineageSnapshotSummary,
    LineageGraphResponse,
    MetricSummary,
    MetricObservationSummary,
    MetricObservationScheduleSummary,
    QueueHealthResponse,
    ReplayResult,
    ReceiptInvestigationResponse,
    ReceiptInvestigationPlanResponse,
    SourceVersionSummary,
    StaticLineageRequest,
    StaticLineageResult,
    WorkspaceAuditEventSummary,
)


class RemoteMetricTraceError(RuntimeError):
    def __init__(self, status_code: int, code: str, message: str):
        self.status_code, self.code = status_code, code
        super().__init__(message)


class MetricTraceClient:
    def __init__(self, base_url: str, token: str = "", timeout_seconds: float = 30):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout_seconds = timeout_seconds

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def _request(self, method: str, path: str, json: dict | None = None) -> dict[str, Any]:
        try:
            import httpx
        except ImportError as exc:
            raise RuntimeError("Install metrictrace-lite[remote] for remote API support.") from exc
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.request(
                    method, f"{self.base_url}{path}", headers=self._headers(), json=json
                )
        except httpx.HTTPError as exc:
            raise RemoteMetricTraceError(
                0, "remote_unavailable", "Remote MetricTrace request could not be completed."
            ) from exc
        if response.is_error:
            try:
                detail = response.json().get("detail", "Remote MetricTrace request failed")
            except ValueError:
                detail = "Remote MetricTrace request failed"
            raise RemoteMetricTraceError(response.status_code, "remote_error", str(detail))
        try:
            return response.json()
        except ValueError as exc:
            raise RemoteMetricTraceError(
                response.status_code,
                "remote_protocol_error",
                "Remote MetricTrace returned an invalid JSON response.",
            ) from exc

    def run_four_way_replay(self, request: FourWayReplayRequest) -> ReplayResult:
        data = self._request("POST", "/api/v1/metrictrace/replays", request.__dict__)
        return ReplayResult(replay_id=data["replay_id"], status=data["status"], attribution=data.get("attribution"))

    def get_replay(self, replay_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/metrictrace/replays/{replay_id}")

    def list_data_sources(self, workspace_id: str) -> list[DataSourceSummary]:
        """List only sources authorized for the caller's workspace."""
        return cast(list[DataSourceSummary], self._request(
            "GET", f"/api/v1/metrictrace/sources?workspace_id={quote(workspace_id, safe='')}"
        )["sources"])

    def list_dataset_versions(self, workspace_id: str) -> list[DatasetVersionSummary]:
        """List immutable, replay-eligible dataset versions for one workspace."""
        return cast(list[DatasetVersionSummary], self._request(
            "GET", f"/api/v1/metrictrace/replay-options?workspace_id={quote(workspace_id, safe='')}"
        )["dataset_versions"])

    def list_source_versions(
        self,
        workspace_id: str,
        source_id: str,
        known_at: str | None = None,
        source_observed_at: str | None = None,
    ) -> list[SourceVersionSummary]:
        """Read one authorized source's immutable bitemporal version history."""
        query = f"workspace_id={quote(workspace_id, safe='')}"
        if known_at:
            query += f"&known_at={quote(known_at, safe='')}"
        if source_observed_at:
            query += f"&source_observed_at={quote(source_observed_at, safe='')}"
        return cast(list[SourceVersionSummary], self._request(
            "GET",
            "/api/v1/metrictrace/sources/"
            f"{quote(source_id, safe='')}/versions?{query}",
        )["versions"])

    def list_metrics(self, workspace_id: str) -> list[MetricSummary]:
        """List unique metric identities available to authorized replay definitions."""
        options = self._request(
            "GET", f"/api/v1/metrictrace/replay-options?workspace_id={quote(workspace_id, safe='')}"
        )
        metrics = {
            item["metric_id"]: {"id": item["metric_id"], "name": item["metric_name"]}
            for item in options["metric_definitions"]
        }
        return cast(list[MetricSummary], [metrics[metric_id] for metric_id in sorted(metrics)])

    def list_metric_observations(
        self, workspace_id: str, definition_id: str, limit: int = 100
    ) -> list[MetricObservationSummary]:
        """Read bounded persisted metric executions from one authorized definition."""
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500.")
        return cast(list[MetricObservationSummary], self._request(
            "GET",
            "/api/v1/metrictrace/observations?"
            f"workspace_id={quote(workspace_id, safe='')}&"
            f"definition_id={quote(definition_id, safe='')}&limit={limit}",
        )["observations"])

    def create_metric_observation_schedule(
        self, workspace_id: str, definition_id: str, source_id: str, interval_seconds: int
    ) -> MetricObservationScheduleSummary:
        """Explicitly enable one remote observation schedule."""
        if not 300 <= interval_seconds <= 2_592_000:
            raise ValueError("interval_seconds must be between 300 seconds and 30 days.")
        return cast(MetricObservationScheduleSummary, self._request(
            "POST",
            "/api/v1/metrictrace/observation-schedules",
            {
                "workspace_id": workspace_id,
                "definition_id": definition_id,
                "source_id": source_id,
                "interval_seconds": interval_seconds,
            },
        ))

    def list_metric_observation_schedules(
        self, workspace_id: str
    ) -> list[MetricObservationScheduleSummary]:
        return cast(list[MetricObservationScheduleSummary], self._request(
            "GET",
            "/api/v1/metrictrace/observation-schedules?"
            f"workspace_id={quote(workspace_id, safe='')}",
        )["schedules"])

    def deactivate_metric_observation_schedule(
        self, workspace_id: str, schedule_id: str
    ) -> MetricObservationScheduleSummary:
        """Disable a remote schedule; an already-claimed job is safely skipped."""
        return cast(MetricObservationScheduleSummary, self._request(
            "DELETE",
            "/api/v1/metrictrace/observation-schedules/"
            f"{quote(schedule_id, safe='')}?workspace_id={quote(workspace_id, safe='')}",
        ))

    def get_queue_health(self, workspace_id: str) -> QueueHealthResponse:
        """Read tenant-scoped aggregate queue health without worker internals."""
        return cast(QueueHealthResponse, self._request(
            "GET",
            f"/api/v1/metrictrace/system-health?workspace_id={quote(workspace_id, safe='')}",
        ))

    def capture_snapshot(self, workspace_id: str, source_id: str) -> dict[str, Any]:
        """Queue an authorized PostgreSQL capture; this changes remote state."""
        return self._request(
            "POST",
            f"/api/v1/metrictrace/sources/{quote(source_id, safe='')}/captures?workspace_id={quote(workspace_id, safe='')}",
        )

    def compare_dataset_versions(
        self, workspace_id: str, old_version_id: str, new_version_id: str, key_columns: list[str]
    ) -> dict[str, Any]:
        """Compare two authorized immutable versions without exposing object paths."""
        return self._request(
            "POST",
            "/api/v1/metrictrace/dataset-diff",
            {
                "workspace_id": workspace_id,
                "old_version_id": old_version_id,
                "new_version_id": new_version_id,
                "key_columns": key_columns,
            },
        )

    def evaluate_contracts(
        self, workspace_id: str, contract_id: str, dataset_version_id: str
    ) -> dict[str, Any]:
        """Persist an explicit evaluation against an authorized immutable version."""
        return self._request(
            "POST",
            f"/api/v1/metrictrace/contracts/{quote(contract_id, safe='')}/evaluations",
            {"workspace_id": workspace_id, "dataset_version_id": dataset_version_id},
        )

    def get_decision_receipt(self, receipt_id: str) -> dict[str, Any]:
        """Retrieve platform verification for a tenant-authorized receipt."""
        return self._request(
            "GET", f"/api/v1/metrictrace/decision-receipts/{quote(receipt_id, safe='')}"
        )

    def get_decision_receipt_investigation(
        self, receipt_id: str
    ) -> ReceiptInvestigationResponse:
        """Read the deterministic evidence-grounded brief for one authorized receipt."""
        return cast(ReceiptInvestigationResponse, self._request(
            "GET",
            f"/api/v1/metrictrace/decision-receipts/{quote(receipt_id, safe='')}/investigation",
        ))

    def plan_decision_receipt_investigation(
        self, receipt_id: str, question: str | None = None
    ) -> ReceiptInvestigationPlanResponse:
        """Build, but do not execute, a bounded plan from one authorized receipt."""
        return cast(ReceiptInvestigationPlanResponse, self._request(
            "POST",
            f"/api/v1/metrictrace/decision-receipts/{quote(receipt_id, safe='')}/investigation-plan",
            {"question": question},
        ))

    def run_canonical_demo(self) -> dict[str, Any]:
        return self._request("POST", "/api/v1/metrictrace/demo")

    def inspect_static_lineage(self, request: StaticLineageRequest) -> StaticLineageResult:
        """Inspect tenant-scoped static dependencies through the Platform API."""
        data = self._request("POST", "/api/v1/metrictrace/lineage/inspect", request.__dict__)
        return StaticLineageResult(lineage=data["lineage"])

    def list_lineage_snapshots(
        self,
        workspace_id: str,
        definition_id: str | None = None,
        dataset_version_id: str | None = None,
    ) -> list[LineageSnapshotSummary]:
        """Read persisted static lineage evidence scoped to one tenant workspace."""
        query = f"workspace_id={quote(workspace_id, safe='')}"
        if definition_id:
            query += f"&definition_id={quote(definition_id, safe='')}"
        if dataset_version_id:
            query += f"&dataset_version_id={quote(dataset_version_id, safe='')}"
        return cast(
            list[LineageSnapshotSummary],
            self._request("GET", f"/api/v1/metrictrace/lineage/snapshots?{query}")["snapshots"],
        )

    def get_lineage_graph(
        self,
        workspace_id: str,
        *,
        definition_id: str | None = None,
        dataset_version_id: str | None = None,
    ) -> LineageGraphResponse:
        """Traverse retained static lineage for exactly one authorized graph anchor."""
        if bool(definition_id) == bool(dataset_version_id):
            raise ValueError("Provide exactly one of definition_id or dataset_version_id.")
        anchor = (
            f"definition_id={quote(definition_id, safe='')}"
            if definition_id
            else f"dataset_version_id={quote(dataset_version_id, safe='')}"
        )
        return cast(LineageGraphResponse, self._request(
            "GET",
            "/api/v1/metrictrace/lineage/graph?"
            f"workspace_id={quote(workspace_id, safe='')}&{anchor}",
        ))

    def list_incidents(self, workspace_id: str) -> list[IncidentSummary]:
        return cast(list[IncidentSummary], self._request(
            "GET", f"/api/v1/metrictrace/incidents?workspace_id={quote(workspace_id, safe='')}"
        )["incidents"])

    def get_incident(self, incident_id: str) -> IncidentDetail:
        """Read retained incident evidence through the same tenant-scoped API."""
        return cast(IncidentDetail, self._request(
            "GET", f"/api/v1/metrictrace/incidents/{quote(incident_id, safe='')}"
        ))

    def transition_incident(self, incident_id: str, request: IncidentTransitionRequest) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/metrictrace/incidents/{quote(incident_id, safe='')}/transition",
            request.__dict__,
        )

    def list_incident_notification_targets(
        self, workspace_id: str
    ) -> list[IncidentNotificationTargetSummary]:
        """List owner-authorized Slack incident destinations for one workspace."""
        return cast(list[IncidentNotificationTargetSummary], self._request(
            "GET",
            "/api/v1/metrictrace/incident-notification-targets?"
            f"workspace_id={quote(workspace_id, safe='')}",
        )["targets"])

    def create_incident_notification_target(
        self, workspace_id: str, channel: str | None = None
    ) -> IncidentNotificationTargetSummary:
        """Explicitly enable the caller's connected Slack destination as an owner."""
        payload: dict[str, str] = {"workspace_id": workspace_id}
        if channel:
            payload["channel"] = channel
        return cast(IncidentNotificationTargetSummary, self._request(
            "POST", "/api/v1/metrictrace/incident-notification-targets", payload
        ))

    def deactivate_incident_notification_target(
        self, workspace_id: str, target_id: str
    ) -> IncidentNotificationTargetSummary:
        """Disable a destination without deleting the operational evidence record."""
        return cast(IncidentNotificationTargetSummary, self._request(
            "DELETE",
            "/api/v1/metrictrace/incident-notification-targets/"
            f"{quote(target_id, safe='')}?workspace_id={quote(workspace_id, safe='')}",
        ))

    def list_workspace_audit_events(
        self, workspace_id: str, limit: int = 100
    ) -> list[WorkspaceAuditEventSummary]:
        """Read bounded, owner-authorized non-secret audit history."""
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        return cast(list[WorkspaceAuditEventSummary], self._request(
            "GET",
            "/api/v1/metrictrace/audit-events?"
            f"workspace_id={quote(workspace_id, safe='')}&limit={limit}",
        )["events"])

    def ingest_cdc_events(self, source_id: str, request: CdcIngestRequest) -> dict[str, Any]:
        """Submit a bounded event batch to an explicitly CDC-enabled remote source."""
        return self._request(
            "POST",
            f"/api/v1/metrictrace/sources/{quote(source_id, safe='')}/cdc-events",
            request.__dict__,
        )

    def get_cdc_checkpoint(self, workspace_id: str, source_id: str) -> CdcCheckpointStatus:
        """Read remote CDC acknowledgement metadata for one authorized source."""
        return cast(CdcCheckpointStatus, self._request(
            "GET",
            "/api/v1/metrictrace/sources/"
            f"{quote(source_id, safe='')}/cdc-checkpoint?workspace_id={quote(workspace_id, safe='')}",
        ))

