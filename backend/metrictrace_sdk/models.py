from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NotRequired, TypedDict


class DataSourceSummary(TypedDict):
    """Tenant-authorized source metadata returned by the remote SDK."""

    id: str
    name: str
    source_type: str
    capture_status: str
    connection_id: str | None
    tables: list[dict[str, Any]]
    schedule_seconds: int | None
    version_count: int
    latest_version_id: str | None
    latest_captured_at: str | None


class DatasetVersionSummary(TypedDict):
    id: str
    source_id: str
    source_name: str
    captured_at: str
    content_hash: str


class SourceVersionSummary(TypedDict):
    id: str
    parent_version_id: str | None
    captured_at: str
    source_snapshot_at: str | None
    knowledge_recorded_at: str
    temporal_summary: dict[str, Any]
    content_hash: str
    row_count: int
    byte_size: int
    consistency_level: str


class MetricSummary(TypedDict):
    id: str
    name: str


class CdcCheckpointStatus(TypedDict):
    source_id: str
    ingestion_enabled: bool
    checkpoint_lsn: str | None
    accepted_event_count: int
    updated_at: str | None


class LineageSnapshotSummary(TypedDict):
    id: str
    definition_id: str
    dataset_version_id: str
    fingerprint: str
    created_at: str
    lineage: dict[str, Any]


class LineageGraphResponse(TypedDict):
    scope: str
    status: str
    nodes: list[dict[str, Any]]
    edges: list[dict[str, str]]
    cycles: list[list[str]]
    snapshot_count: int
    limitations: list[str]


class MetricObservationSummary(TypedDict):
    id: str
    definition_id: str
    dataset_version_id: str
    schedule_id: str | None
    result: str | None
    status: str
    warnings: list[Any]
    duration_ms: int
    created_at: str


class MetricObservationScheduleSummary(TypedDict):
    id: str
    workspace_id: str
    definition_id: str
    source_id: str
    interval_seconds: int
    is_active: bool
    last_enqueued_at: str | None
    created_at: str
    updated_at: str


class QueueHealthResponse(TypedDict):
    queue: dict[str, Any]
    components: list[dict[str, Any]]
    limitations: list[str]


class ReceiptInvestigationResponse(TypedDict):
    receipt_id: str
    evidence_availability: dict[str, Any]
    investigation: dict[str, Any]
    warning: NotRequired[str]


class ReceiptInvestigationPlanResponse(TypedDict):
    receipt_id: str
    evidence_availability: dict[str, Any]
    plan: dict[str, Any]


class IncidentSummary(TypedDict):
    id: str
    title: str
    status: str
    evidence_fingerprint: str
    transition_history: list[dict[str, Any]]
    created_at: str
    updated_at: str


class IncidentDetail(TypedDict):
    incident: IncidentSummary
    evidence: dict[str, Any]
    linked_evidence: dict[str, Any]


class IncidentNotificationTargetSummary(TypedDict):
    id: str
    plugin_id: str
    channel: str | None
    is_active: bool
    created_at: str
    updated_at: str


class WorkspaceAuditEventSummary(TypedDict):
    id: str
    event_type: str
    resource_type: str
    resource_id: str
    metadata: dict[str, Any]
    created_at: str


@dataclass(frozen=True)
class FourWayReplayRequest:
    workspace_id: str
    old_version_id: str
    new_version_id: str
    old_definition_id: str
    new_definition_id: str


@dataclass(frozen=True)
class ReplayResult:
    replay_id: str
    status: str
    attribution: dict[str, Any] | None


@dataclass(frozen=True)
class StaticLineageRequest:
    workspace_id: str
    sql: str
    tables: list[str]


@dataclass(frozen=True)
class StaticLineageResult:
    lineage: dict[str, Any]


@dataclass(frozen=True)
class IncidentTransitionRequest:
    status: str


@dataclass(frozen=True)
class CdcIngestRequest:
    workspace_id: str
    events: list[dict[str, Any]]

