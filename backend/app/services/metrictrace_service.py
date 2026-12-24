"""Deterministic capture and replay service.

This module intentionally contains no LLM dependency. It is the authority for
historical numbers and produces a durable evidence record for every replay.
"""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.domain.attribution import four_way_attribution
from app.infrastructure.capture import CaptureLimits, CaptureTable, PostgresSnapshotCapture
from app.infrastructure.storage import LocalParquetStorage
from app.infrastructure.storage.snapshot_store import LocalSnapshotStore, snapshot_store_from_settings
from app.infrastructure.storage import durable_small
from app.services.connection_service import ConnectionService
from app.models.metrictrace import (
    ContractEvaluation,
    CdcCheckpoint,
    DecisionReceipt,
    DatasetVersion,
    DurableJob,
    Metric,
    MetricContract,
    MetricDefinition,
    MetricObservation,
    MetricObservationSchedule,
    MetricLineageSnapshot,
    MetricIncident,
    IncidentNotificationTarget,
    MetricPromotion,
    MetricSource,
    ReplayCell,
    ReplayJob,
    RuntimeHeartbeat,
    RegressionPolicy,
    ShadowExecution,
    Workspace,
    WorkspaceAuditEvent,
    WorkspaceMember,
)
from app.models.connection import DBConnection
from app.models.plugin import PluginConnection
from app.services.job_queue import DurableJobQueue
from app.services.plugin_service import PluginService
from app.models.user import User
from metrictrace_sdk.lineage import inspect_sql_lineage
from metrictrace_sdk.dataset_diff import DatasetDiffError, compare_datasets
from metrictrace_sdk.regression import check_sql_regression, validate_regression_thresholds
from metrictrace_sdk.join_audit import JoinAuditError, audit_sql_joins
from metrictrace_sdk.contracts import ContractError, ERROR, PASS, evaluate_contracts
from metrictrace_sdk.reporting import (
    create_platform_decision_receipt,
    build_platform_investigation_plan,
    generate_platform_investigation_report,
    verify_platform_decision_receipt,
)
from metrictrace_sdk.cdc import validate_cdc_batch
from metrictrace_sdk.local_replay import LocalReplayLimits, execute_local_scalar_in_process
from metrictrace_sdk.metric_pair import build_metric_pair, encode_scope, decode_scope, MetricPairConflict


class IncidentDeliveryUnavailable(ValueError):
    """A lifecycle alert is stale, unbound, or possibly already sent."""


def _incident_time(value: datetime) -> str:
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()


class MetricTraceService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.storage = LocalParquetStorage(get_settings().historical_storage_dir)

    async def workspace_for_user(self, user: User, *, owned_demo: bool = False) -> Workspace:
        # The authenticated principal's existing row is the per-owner
        # initialization lock. No global/advisory lock or workspace creation
        # occurs until this lock has been acquired in the current transaction.
        owner = await self.db.get(User, user.id, with_for_update=True, populate_existing=True)
        if owner is None:
            raise LookupError("Workspace owner is unavailable")
        query = select(Workspace).join(WorkspaceMember).where(WorkspaceMember.user_id == owner.id)
        # Prefer a previously initialized owned fixture for both demo and
        # default workspace reads, so Replay Lab sees the same canonical IDs.
        has_fixture = select(MetricSource.id).where(
            MetricSource.workspace_id == Workspace.id,
            MetricSource.name == "Monday revenue fixture",
            MetricSource.source_type == "fixture",
        ).exists()
        if owned_demo:
            # A shared/editor-only workspace must not silently receive demo data.
            query = query.where(WorkspaceMember.role == "owner")
        query = query.order_by(((WorkspaceMember.role == "owner") & has_fixture).desc(), Workspace.created_at, Workspace.id).limit(1)
        workspace = (await self.db.execute(query)).scalars().first()
        if workspace:
            if owned_demo:
                # Two distinct owners may share a workspace. Serialize its
                # fixture initialization too, without locking unrelated owners.
                workspace = await self.db.get(Workspace, workspace.id, with_for_update=True, populate_existing=True)
                await self._workspace_owner(owner, workspace.id)
            return workspace
        workspace = Workspace(name=f"{owner.name or owner.email}'s workspace")
        self.db.add(workspace)
        await self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id=owner.id, role="owner"))
        await self.db.flush()
        return workspace

    async def create_incident(self, user: User, workspace_id: UUID, title: str, evidence: dict) -> MetricIncident:
        await self._workspace_writer(user, workspace_id)
        fingerprint = hashlib.sha256(json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        existing = (await self.db.execute(select(MetricIncident).where(MetricIncident.workspace_id == workspace_id, MetricIncident.evidence_fingerprint == fingerprint))).scalars().first()
        if existing:
            return existing
        incident = MetricIncident(workspace_id=workspace_id, title=title, evidence_fingerprint=fingerprint, evidence=evidence)
        self.db.add(incident)
        await self.db.flush()
        self._record_audit(user, workspace_id, "incident.created", "incident", incident.id)
        await self._enqueue_incident_notifications(incident, "opened", {
            "id": str(incident.id), "ordinal": 0, "at": _incident_time(incident.created_at),
            "to": "OPEN", "title": incident.title,
        })
        return incident

    async def transition_incident(self, user: User, incident_id: UUID, status: str) -> MetricIncident:
        incident = await self.db.get(MetricIncident, incident_id, with_for_update=True, populate_existing=True)
        if incident is None:
            raise LookupError("Incident not found")
        await self._workspace_writer(user, incident.workspace_id)
        allowed = {"OPEN": {"ACKNOWLEDGED", "RESOLVED"}, "ACKNOWLEDGED": {"INVESTIGATING", "RESOLVED"}, "INVESTIGATING": {"RESOLVED"}, "RESOLVED": {"REOPENED"}, "REOPENED": {"ACKNOWLEDGED", "INVESTIGATING", "RESOLVED"}}
        if status not in allowed.get(incident.status, set()):
            raise ValueError("Incident transition is not allowed from its current status.")
        history = list(incident.transition_history or [])
        transition = {"id": str(uuid.uuid4()), "ordinal": len(history) + 1, "title": incident.title,
                      "from": incident.status, "to": status, "at": datetime.now(timezone.utc).isoformat()}
        history.append(transition)
        incident.transition_history = history
        incident.status = status
        await self.db.flush()
        self._record_audit(user, incident.workspace_id, "incident.transitioned", "incident", incident.id, {"status": status})
        await self._enqueue_incident_notifications(incident, "transitioned", transition)
        return incident

    async def create_incident_notification_target(
        self, user: User, workspace_id: UUID, channel: str | None
    ) -> IncidentNotificationTarget:
        """Explicitly authorize durable Slack incident delivery for an owned workspace."""
        await self._workspace_owner(user, workspace_id)
        connection = (
            await self.db.execute(
                select(PluginConnection).where(
                    PluginConnection.user_id == user.id,
                    PluginConnection.plugin_id == "slack",
                    PluginConnection.status == "connected",
                )
            )
        ).scalars().first()
        if connection is None:
            raise ValueError("Connect Slack before enabling incident notifications.")
        normalized_channel = (channel or "").strip()
        if connection.auth_type != "webhook" and not normalized_channel:
            raise ValueError("A Slack channel is required for a bot-token connection.")
        if connection.auth_type == "webhook":
            normalized_channel = ""
        existing = (
            await self.db.execute(
                select(IncidentNotificationTarget).where(
                    IncidentNotificationTarget.workspace_id == workspace_id,
                    IncidentNotificationTarget.owner_user_id == user.id,
                    IncidentNotificationTarget.plugin_id == "slack",
                    IncidentNotificationTarget.channel == normalized_channel,
                )
            )
        ).scalars().first()
        if existing:
            existing.is_active = True
            await self.db.flush()
            self._record_audit(user, workspace_id, "incident_notification.enabled", "incident_notification_target", existing.id, {"plugin_id": "slack", "channel": existing.channel or "incoming_webhook"})
            return existing
        target = IncidentNotificationTarget(
            workspace_id=workspace_id,
            owner_user_id=user.id,
            plugin_id="slack",
            channel=normalized_channel,
        )
        self.db.add(target)
        await self.db.flush()
        self._record_audit(user, workspace_id, "incident_notification.enabled", "incident_notification_target", target.id, {"plugin_id": "slack", "channel": target.channel or "incoming_webhook"})
        return target

    async def incident_notification_targets_for_user(
        self, user: User, workspace_id: UUID
    ) -> list[IncidentNotificationTarget]:
        await self._workspace_owner(user, workspace_id)
        return list(
            (
                await self.db.execute(
                    select(IncidentNotificationTarget)
                    .where(IncidentNotificationTarget.workspace_id == workspace_id)
                    .order_by(IncidentNotificationTarget.created_at.desc())
                )
            ).scalars()
        )

    async def deactivate_incident_notification_target(
        self, user: User, workspace_id: UUID, target_id: UUID
    ) -> IncidentNotificationTarget:
        await self._workspace_owner(user, workspace_id)
        target = await self.db.get(IncidentNotificationTarget, target_id)
        if target is None or target.workspace_id != workspace_id:
            raise LookupError("Incident notification target not found")
        target.is_active = False
        await self.db.flush()
        self._record_audit(user, workspace_id, "incident_notification.disabled", "incident_notification_target", target.id, {"plugin_id": "slack", "channel": target.channel or "incoming_webhook"})
        return target

    async def workspace_audit_events_for_user(
        self, user: User, workspace_id: UUID, limit: int
    ) -> list[WorkspaceAuditEvent]:
        await self._workspace_owner(user, workspace_id)
        return list(
            (
                await self.db.execute(
                    select(WorkspaceAuditEvent)
                    .where(WorkspaceAuditEvent.workspace_id == workspace_id)
                    .order_by(WorkspaceAuditEvent.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )

    def _record_audit(
        self,
        actor: User,
        workspace_id: UUID,
        event_type: str,
        resource_type: str,
        resource_id: UUID,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.db.add(
            WorkspaceAuditEvent(
                workspace_id=workspace_id,
                actor_user_id=actor.id,
                event_type=event_type,
                resource_type=resource_type,
                resource_id=str(resource_id),
                metadata_json=metadata or {},
            )
        )

    @staticmethod
    def _audit_event_read(event: WorkspaceAuditEvent) -> dict[str, Any]:
        return {
            "id": str(event.id),
            "event_type": event.event_type,
            "resource_type": event.resource_type,
            "resource_id": event.resource_id,
            "metadata": event.metadata_json,
            "created_at": event.created_at.isoformat(),
        }

    @staticmethod
    def _notification_target_read(target: IncidentNotificationTarget) -> dict[str, Any]:
        return {
            "id": str(target.id),
            "plugin_id": target.plugin_id,
            "channel": target.channel or None,
            "is_active": target.is_active,
            "created_at": target.created_at.isoformat(),
            "updated_at": target.updated_at.isoformat(),
        }

    async def _enqueue_incident_notifications(self, incident: MetricIncident, event: str, snapshot: dict) -> None:
        targets = list((await self.db.execute(select(IncidentNotificationTarget).where(
            IncidentNotificationTarget.workspace_id == incident.workspace_id,
            IncidentNotificationTarget.is_active.is_(True),
            IncidentNotificationTarget.plugin_id == "slack",
        ))).scalars())
        queue = DurableJobQueue(self.db)
        for target in targets:
            # Transition identity, not the destination status, distinguishes
            # repeated RESOLVED/REOPENED cycles. Enqueue shares the transaction.
            key = hashlib.sha256(f"{incident.id}:{target.id}:{event}:{snapshot['id']}".encode()).hexdigest()
            await queue.enqueue(incident.workspace_id, "INCIDENT_NOTIFICATION", {
                "incident_id": str(incident.id), "target_id": str(target.id), "event": event,
                "snapshot": dict(snapshot), "target_owner": str(target.owner_user_id),
                "target_channel": target.channel, "target_revision": _incident_time(target.updated_at),
            }, f"incident-notification:v2:{key}", max_attempts=3, priority=40)

    async def execute_incident_notification(
        self, job_id: UUID, queue: DurableJobQueue, worker_id: str, fencing_token: int,
    ) -> dict[str, Any]:
        """Send at most one attempted dispatch per event; ambiguity stays explicit."""
        job = await queue._owned(job_id, worker_id, fencing_token)
        payload = job.input_payload
        try:
            incident_id, target_id = UUID(payload["incident_id"]), UUID(payload["target_id"])
            event, snapshot = payload["event"], payload["snapshot"]
            event_id = UUID(snapshot["id"])
            ordinal = snapshot["ordinal"]
            if (job.job_type != "INCIDENT_NOTIFICATION" or job.result_reference is not None
                or event not in {"opened", "transitioned"} or type(ordinal) is not int
                or not isinstance(snapshot["title"], str) or not isinstance(snapshot["at"], str)):
                raise ValueError
            key = hashlib.sha256(f"{incident_id}:{target_id}:{event}:{event_id}".encode()).hexdigest()
            if job.idempotency_key != f"incident-notification:v2:{key}":
                raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            # Legacy jobs have no reconstructable original event. Do not
            # relabel current state or resend an ambiguous dispatch.
            raise IncidentDeliveryUnavailable("Incident notification cannot be safely dispatched.") from exc
        incident = await self.db.get(MetricIncident, incident_id, populate_existing=True)
        target = await self.db.get(IncidentNotificationTarget, target_id, with_for_update=True, populate_existing=True)
        workspace_id = job.workspace_id
        if (incident is None or target is None or not target.is_active
            or incident.workspace_id != workspace_id or target.workspace_id != workspace_id
            or target.plugin_id != "slack" or str(target.owner_user_id) != payload.get("target_owner")
            or target.channel != payload.get("target_channel") or _incident_time(target.updated_at) != payload.get("target_revision")):
            raise IncidentDeliveryUnavailable("Incident notification is no longer authorized.")
        if event == "opened":
            if ordinal != 0 or event_id != incident.id or snapshot.get("to") != "OPEN" or snapshot["at"] != _incident_time(incident.created_at):
                raise IncidentDeliveryUnavailable("Incident notification event is invalid.")
        elif not (1 <= ordinal <= len(incident.transition_history or []) and incident.transition_history[ordinal-1] == snapshot):
            raise IncidentDeliveryUnavailable("Incident notification event is invalid.")
        member = (await self.db.execute(select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == target.owner_user_id,
            WorkspaceMember.role == "owner",
        ))).scalars().first()
        connection = (await self.db.execute(select(PluginConnection).where(
            PluginConnection.user_id == target.owner_user_id, PluginConnection.plugin_id == "slack",
            PluginConnection.status == "connected",
        ))).scalars().first()
        if not member or not connection or (connection.auth_type == "webhook") != (not target.channel):
            raise IncidentDeliveryUnavailable("Incident notification is no longer authorized.")
        message = (f"MetricTrace incident {event}: {snapshot['title']}\nStatus: {snapshot['to']}\n"
                   f"Event time: {snapshot['at']}\nIncident ID: {incident_id}\nEvent ID: {event_id}")
        params = {"text": message}
        if target.channel:
            params["channel"] = target.channel
        owner_id = target.owner_user_id
        # Commit a dispatch intent before the untransactional external action.
        # An expired lease/restart must never silently send this event again.
        job.result_reference = {"delivery_state": "DISPATCH_UNCONFIRMED", "event_id": str(event_id)}
        await self.db.commit()
        try:
            result = await PluginService(self.db).execute_action(owner_id, "slack", "post_message", params, state_change_authorized=True)
            if getattr(result, "success", False) is not True:
                raise ValueError("Delivery not confirmed")
        except Exception as exc:
            raise IncidentDeliveryUnavailable("Slack delivery outcome is unconfirmed; no automatic resend.") from exc
        return {"incident_id": str(incident_id), "target_id": str(target_id), "event": event,
                "event_id": str(event_id), "ordinal": ordinal, "delivery_state": "CONFIRMED", "summary": result.summary}

    async def incidents_for_user(self, user: User, workspace_id: UUID) -> list[MetricIncident]:
        await self._owned_workspace(user, workspace_id)
        return list((await self.db.execute(select(MetricIncident).where(MetricIncident.workspace_id == workspace_id).order_by(MetricIncident.updated_at.desc()))).scalars())

    async def incident_for_user(self, user: User, incident_id: UUID) -> dict[str, Any]:
        """Read one incident and its retained, tenant-scoped triggering evidence.

        Incidents deliberately retain an immutable fingerprint instead of a
        client-provided URL.  The lookup below resolves only records that still
        belong to the same workspace, so an incident cannot be used to probe
        another tenant's contract or shadow-run evidence.
        """
        incident = await self.db.get(MetricIncident, incident_id)
        if incident is None:
            raise LookupError("Incident not found")
        await self._owned_workspace(user, incident.workspace_id)
        evidence = incident.evidence if isinstance(incident.evidence, dict) else {}
        kind = evidence.get("kind")
        linked: dict[str, Any] = {"kind": kind, "state": "NOT_LINKED"}
        if kind == "contract_evaluation" and isinstance(evidence.get("evaluation_fingerprint"), str):
            evaluation = (
                await self.db.execute(
                    select(ContractEvaluation)
                    .where(
                        ContractEvaluation.workspace_id == incident.workspace_id,
                        ContractEvaluation.input_fingerprint == evidence["evaluation_fingerprint"],
                    )
                    .order_by(ContractEvaluation.created_at.desc())
                )
            ).scalars().first()
            linked = (
                {"kind": kind, "state": "AVAILABLE", "contract_evaluation": self._evaluation_read(evaluation)}
                if evaluation
                else {"kind": kind, "state": "MISSING"}
            )
        elif kind == "shadow_execution" and isinstance(evidence.get("shadow_fingerprint"), str):
            shadow = (
                await self.db.execute(
                    select(ShadowExecution)
                    .where(
                        ShadowExecution.workspace_id == incident.workspace_id,
                        ShadowExecution.input_fingerprint == evidence["shadow_fingerprint"],
                    )
                    .order_by(ShadowExecution.created_at.desc())
                )
            ).scalars().first()
            linked = (
                {
                    "kind": kind,
                    "state": "AVAILABLE",
                    "shadow_execution": {
                        "id": str(shadow.id),
                        "status": shadow.status,
                        "policy_id": str(shadow.policy_id),
                        "dataset_version_id": str(shadow.dataset_version_id),
                        "input_fingerprint": shadow.input_fingerprint,
                        "report": shadow.report,
                        "created_at": shadow.created_at.isoformat(),
                    },
                }
                if shadow
                else {"kind": kind, "state": "MISSING"}
            )
        return {
            "incident": self._incident_read(incident),
            "evidence": evidence,
            "linked_evidence": linked,
        }

    @staticmethod
    def _incident_read(incident: MetricIncident) -> dict[str, Any]:
        return {
            "id": str(incident.id),
            "title": incident.title,
            "status": incident.status,
            "evidence_fingerprint": incident.evidence_fingerprint,
            "transition_history": incident.transition_history,
            "created_at": incident.created_at.isoformat(),
            "updated_at": incident.updated_at.isoformat(),
        }

    async def _owned_workspace(self, user: User, workspace_id: UUID) -> Workspace:
        result = await self.db.execute(
            select(Workspace)
            .join(WorkspaceMember)
            .where(Workspace.id == workspace_id, WorkspaceMember.user_id == user.id)
        )
        workspace = result.scalars().first()
        if not workspace:
            raise LookupError("Workspace not found")
        return workspace

    async def _workspace_owner(self, user: User, workspace_id: UUID) -> Workspace:
        result = await self.db.execute(
            select(Workspace)
            .join(WorkspaceMember)
            .where(
                Workspace.id == workspace_id,
                WorkspaceMember.user_id == user.id,
                WorkspaceMember.role == "owner",
            )
        )
        workspace = result.scalars().first()
        if not workspace:
            raise LookupError("Workspace owner access is required")
        return workspace

    async def _workspace_writer(self, user: User, workspace_id: UUID) -> Workspace:
        """Authorize a state change without granting workspace administration."""
        result = await self.db.execute(
            select(Workspace)
            .join(WorkspaceMember)
            .where(
                Workspace.id == workspace_id,
                WorkspaceMember.user_id == user.id,
                WorkspaceMember.role.in_(("owner", "editor")),
            )
        )
        workspace = result.scalars().first()
        if not workspace:
            raise LookupError("Workspace write access is required")
        return workspace

    async def inspect_static_lineage(
        self, user: User, workspace_id: UUID, sql: str, allowed_tables: list[str]
    ) -> dict[str, Any]:
        """Run shared static analysis only after tenant-scoped workspace authorization.

        The request contains SQL text and a declared logical allow-list only;
        it neither reads datasets nor discloses other workspace metadata.
        """
        await self._owned_workspace(user, workspace_id)
        return inspect_sql_lineage(sql, allowed_tables)

    async def snapshot_metric_lineage(
        self, user: User, workspace_id: UUID, definition_id: UUID, dataset_version_id: UUID
    ) -> dict[str, Any]:
        """Persist static lineage only after binding it to owned immutable inputs."""
        workspace = await self._workspace_writer(user, workspace_id)
        definition = (await self.db.execute(
            select(MetricDefinition).join(Metric).where(
                MetricDefinition.id == definition_id, Metric.workspace_id == workspace.id
            )
        )).scalars().first()
        dataset = (await self.db.execute(
            select(DatasetVersion).join(MetricSource).where(
                DatasetVersion.id == dataset_version_id, DatasetVersion.status == "ready", MetricSource.workspace_id == workspace.id
            )
        )).scalars().first()
        if definition is None or dataset is None:
            raise LookupError("Metric definition or dataset version is unavailable in this workspace")
        existing = (await self.db.execute(select(MetricLineageSnapshot).where(
            MetricLineageSnapshot.definition_id == definition.id,
            MetricLineageSnapshot.dataset_version_id == dataset.id,
        ))).scalars().first()
        if existing:
            return self._lineage_snapshot_read(existing)
        store = await self._store_for_version(workspace.id, dataset)
        try:
            manifest = json.loads(store.read(workspace.id, dataset.manifest_uri))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise DatasetDiffError("Dataset version manifest is unavailable or invalid.") from exc
        entries = manifest.get("tables")
        tables = [str(entry.get("table", "")).lower() for entry in entries if isinstance(entry, dict) and entry.get("table")] if isinstance(entries, list) else ["source_data"]
        if not tables:
            raise DatasetDiffError("Dataset version has no static SQL tables.")
        report = inspect_sql_lineage(definition.sql, tables)
        report["binding"] = {"definition_id": str(definition.id), "definition_hash": definition.normalized_sql_hash, "dataset_version_id": str(dataset.id), "dataset_content_hash": dataset.content_hash, "authorized_tables": sorted(tables)}
        fingerprint = hashlib.sha256(json.dumps(report, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        snapshot = MetricLineageSnapshot(workspace_id=workspace.id, definition_id=definition.id, dataset_version_id=dataset.id, fingerprint=fingerprint, report=report)
        self.db.add(snapshot)
        await self.db.flush()
        self._record_audit(
            user, workspace.id, "lineage_snapshot.created", "metric_lineage_snapshot", snapshot.id,
            {"definition_id": str(definition.id), "dataset_version_id": str(dataset.id), "fingerprint": fingerprint},
        )
        return self._lineage_snapshot_read(snapshot)

    @staticmethod
    def _lineage_snapshot_read(snapshot: MetricLineageSnapshot) -> dict[str, Any]:
        return {"id": str(snapshot.id), "definition_id": str(snapshot.definition_id), "dataset_version_id": str(snapshot.dataset_version_id), "fingerprint": snapshot.fingerprint, "created_at": snapshot.created_at.isoformat(), "lineage": snapshot.report}

    async def lineage_snapshots_for_user(
        self,
        user: User,
        workspace_id: UUID,
        definition_id: UUID | None = None,
        dataset_version_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        """List persisted immutable lineage evidence within one owned workspace."""
        await self._owned_workspace(user, workspace_id)
        query = select(MetricLineageSnapshot).where(
            MetricLineageSnapshot.workspace_id == workspace_id
        )
        if definition_id is not None:
            query = query.where(MetricLineageSnapshot.definition_id == definition_id)
        if dataset_version_id is not None:
            query = query.where(MetricLineageSnapshot.dataset_version_id == dataset_version_id)
        snapshots = list(
            (
                await self.db.execute(
                    query.order_by(MetricLineageSnapshot.created_at.desc())
                )
            ).scalars()
        )
        return [self._lineage_snapshot_read(snapshot) for snapshot in snapshots]

    async def lineage_graph_for_user(
        self,
        user: User,
        workspace_id: UUID,
        *,
        definition_id: UUID | None = None,
        dataset_version_id: UUID | None = None,
    ) -> dict[str, Any]:
        """Traverse persisted, version-bound static lineage for one tenant.

        This intentionally derives only relationships backed by retained
        snapshots and manifests. It does not imply runtime-plan, catalog, or
        row-level lineage when such evidence has not been recorded.
        """
        workspace = await self._owned_workspace(user, workspace_id)
        if (definition_id is None) == (dataset_version_id is None):
            raise ValueError("Provide exactly one of definition_id or dataset_version_id.")
        if definition_id is not None:
            definition = (
                await self.db.execute(
                    select(MetricDefinition)
                    .join(Metric)
                    .where(MetricDefinition.id == definition_id, Metric.workspace_id == workspace.id)
                )
            ).scalars().first()
            if definition is None:
                raise LookupError("Metric definition is unavailable in this workspace")
        if dataset_version_id is not None:
            dataset = (
                await self.db.execute(
                    select(DatasetVersion)
                    .join(MetricSource)
                    .where(DatasetVersion.id == dataset_version_id, MetricSource.workspace_id == workspace.id)
                )
            ).scalars().first()
            if dataset is None:
                raise LookupError("Dataset version is unavailable in this workspace")

        query = select(MetricLineageSnapshot).where(MetricLineageSnapshot.workspace_id == workspace.id)
        if definition_id is not None:
            query = query.where(MetricLineageSnapshot.definition_id == definition_id)
        if dataset_version_id is not None:
            query = query.where(MetricLineageSnapshot.dataset_version_id == dataset_version_id)
        snapshots = list((await self.db.execute(query.order_by(MetricLineageSnapshot.created_at.desc()).limit(200))).scalars())
        definition_ids = {snapshot.definition_id for snapshot in snapshots}
        dataset_ids = {snapshot.dataset_version_id for snapshot in snapshots}
        if definition_id is not None:
            definition_ids.add(definition_id)
        if dataset_version_id is not None:
            dataset_ids.add(dataset_version_id)
        definitions = {
            item.id: item
            for item in (
                await self.db.execute(
                    select(MetricDefinition)
                    .join(Metric)
                    .where(MetricDefinition.id.in_(definition_ids), Metric.workspace_id == workspace.id)
                )
            ).scalars()
        } if definition_ids else {}
        dataset_rows = list(
            (
                await self.db.execute(
                    select(DatasetVersion, MetricSource)
                    .join(MetricSource, DatasetVersion.source_id == MetricSource.id)
                    .where(DatasetVersion.id.in_(dataset_ids), MetricSource.workspace_id == workspace.id)
                )
            ).all()
        ) if dataset_ids else []
        datasets = {version.id: (version, source) for version, source in dataset_rows}
        nodes: dict[str, dict[str, Any]] = {}
        edge_index: dict[tuple[str, str, str], dict[str, str]] = {}

        def add_node(node_id: str, kind: str, **details: Any) -> None:
            nodes.setdefault(node_id, {"id": node_id, "kind": kind, **details})

        def add_edge(source: str, target: str, kind: str, state: str) -> None:
            edge_index.setdefault(
                (source, target, kind),
                {"source": source, "target": target, "kind": kind, "state": state},
            )

        for item in definitions.values():
            add_node(
                f"definition:{item.id}", "metric_definition", version=item.version,
                sql_hash=item.normalized_sql_hash,
            )
        for version, source in datasets.values():
            source_node = f"source:{source.id}"
            dataset_node = f"dataset_version:{version.id}"
            add_node(source_node, "data_source", name=source.name, source_type=source.source_type)
            add_node(
                dataset_node, "dataset_version", content_hash=version.content_hash,
                captured_at=version.captured_at.isoformat(),
            )
            add_edge(source_node, dataset_node, "captured_version", "VERIFIED")
        for snapshot in snapshots:
            dataset_node = f"dataset_version:{snapshot.dataset_version_id}"
            definition_node = f"definition:{snapshot.definition_id}"
            report = snapshot.report if isinstance(snapshot.report, dict) else {}
            binding = report.get("binding") if isinstance(report.get("binding"), dict) else {}
            authorized_tables = binding.get("authorized_tables") if isinstance(binding.get("authorized_tables"), list) else []
            used_tables = report.get("source_tables") if isinstance(report.get("source_tables"), list) else []
            for table in sorted({str(table) for table in authorized_tables if isinstance(table, str)}):
                table_node = f"table:{snapshot.dataset_version_id}:{table.lower()}"
                add_node(table_node, "snapshot_table", table=table.lower())
                add_edge(dataset_node, table_node, "manifest_table", "VERIFIED")
                if table.lower() in {str(item).lower() for item in used_tables}:
                    add_edge(table_node, definition_node, "static_sql_dependency", "PARTIAL")
            if not used_tables:
                add_edge(dataset_node, definition_node, "snapshot_binding", "PARTIAL")

        edges = sorted(edge_index.values(), key=lambda item: (item["source"], item["target"], item["kind"]))
        adjacency: dict[str, list[str]] = {}
        for edge in edges:
            adjacency.setdefault(edge["source"], []).append(edge["target"])
        cycles: list[list[str]] = []
        visited: set[str] = set()
        active: list[str] = []

        def visit(node: str) -> None:
            if node in active:
                cycles.append(active[active.index(node):] + [node])
                return
            if node in visited:
                return
            visited.add(node)
            active.append(node)
            for target in adjacency.get(node, []):
                visit(target)
            active.pop()

        for node_id in sorted(nodes):
            visit(node_id)
        return {
            "scope": "persisted_version_bound_static_lineage",
            "status": "PARTIAL" if not snapshots else "VERIFIED_STATIC",
            "nodes": [nodes[node_id] for node_id in sorted(nodes)],
            "edges": edges,
            "cycles": cycles,
            "snapshot_count": len(snapshots),
            "limitations": [
                "Static lineage is version-bound but is not runtime-plan, catalog, or row-level lineage.",
                "A missing persisted snapshot is unknown evidence, not proof of no dependency.",
                "Graph traversal is bounded to 200 retained snapshots per request.",
            ],
        }

    async def cleanup_stale_snapshot_attempts(
        self, workspace_id: UUID, retention_seconds: int
    ) -> dict[str, int]:
        """Remove only old, unreferenced capture attempts in one workspace.

        This is intentionally a maintenance primitive, not a public endpoint:
        callers must schedule it under their own operational authorization.
        """
        if retention_seconds < 60:
            raise ValueError("Snapshot attempt retention must be at least 60 seconds.")
        store = snapshot_store_from_settings(get_settings())
        referenced = {
            version.manifest_uri.rsplit("/", 1)[0]
            for version in (await self.db.execute(
                select(DatasetVersion).join(MetricSource).where(MetricSource.workspace_id == workspace_id)
            )).scalars()
        }
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=retention_seconds)
        deleted = retained = 0
        for attempt in store.list_attempts(workspace_id):
            if attempt.prefix in referenced or attempt.modified_at > cutoff:
                retained += 1
                continue
            store.delete_attempt(workspace_id, attempt.prefix)
            deleted += 1
        return {"deleted_attempts": deleted, "retained_attempts": retained}

    async def capture_records(
        self,
        workspace: Workspace,
        source: MetricSource,
        records: list[dict[str, Any]],
        parent_version_id: UUID | None = None,
    ) -> DatasetVersion:
        version_id, manifest_uri, content_hash, byte_size, schema = self.storage.publish_records(
            workspace.id, source.id, records
        )
        version = DatasetVersion(
            id=version_id,
            source_id=source.id,
            parent_version_id=parent_version_id,
            manifest_uri=manifest_uri,
            content_hash=content_hash,
            row_count=len(records),
            byte_size=byte_size,
            schema_json=schema,
            consistency_level="import",
            status="ready",
        )
        self.db.add(version)
        await self.db.flush()
        return version

    async def create_postgres_source(
        self,
        user: User,
        workspace_id: UUID,
        connection_id: UUID,
        name: str,
        tables: list[CaptureTable],
        schedule_seconds: int | None = None,
        cdc_ingestion_enabled: bool = False,
        durable_small_store: bool = False,
    ) -> MetricSource:
        """Register a source without copying its credentials into MetricTrace metadata."""
        workspace = await (self._workspace_owner(user, workspace_id) if durable_small_store else self._workspace_writer(user, workspace_id))
        if durable_small_store:
            if not get_settings().metrictrace_small_durable_capture_enabled:
                raise ValueError("Small durable capture is disabled by the operator.")
            if schedule_seconds is not None or cdc_ingestion_enabled:
                raise ValueError("Small durable sources support only explicit manual captures.")
            if len(tables) > durable_small.MAX_TABLES:
                raise ValueError("A small durable source selects at most sixteen tables.")
        connection = await ConnectionService(self.db).get_connection(connection_id, user.id)
        if connection is None or connection.db_type.lower() not in {"postgres", "postgresql"}:
            raise LookupError("A readable PostgreSQL connection is required.")
        if not tables:
            raise ValueError("At least one table must be selected.")
        if len(tables) > get_settings().metrictrace_capture_max_tables:
            raise ValueError("Selected tables exceed the configured capture limit.")
        if len({table.table.lower() for table in tables}) != len(tables):
            raise ValueError("Capture table names must be unique across schemas.")
        if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table.table) for table in tables):
            raise ValueError("Capture table names must be safe logical SQL identifiers.")
        source = MetricSource(
            workspace_id=workspace.id,
            connection_id=connection.id,
            name=name,
            source_type="postgresql",
            capture_config={
                "tables": [{"schema": table.schema, "table": table.table, "valid_from_column": table.valid_from_column, "valid_to_column": table.valid_to_column} for table in tables],
                "schedule_seconds": schedule_seconds,
                "cdc_ingestion_enabled": cdc_ingestion_enabled,
                **({"durable_small_store": True} if durable_small_store else {}),
            },
            capture_status="ready",
            capabilities={"consistent_snapshot": "postgresql_repeatable_read"},
        )
        self.db.add(source)
        await self.db.flush()
        self._record_audit(
            user, workspace.id, "data_source.created", "metric_source", source.id,
            {"source_type": source.source_type, "table_count": len(tables), "scheduled": schedule_seconds is not None, "cdc_enabled": cdc_ingestion_enabled},
        )
        return source

    async def ingest_cdc_events(self, user: User, workspace_id: UUID, source_id: UUID, events: list[dict]) -> dict:
        await self._workspace_writer(user, workspace_id)
        source = await self.db.get(MetricSource, source_id)
        if source is None or source.workspace_id != workspace_id or source.source_type != "postgresql":
            raise LookupError("PostgreSQL source not found")
        if not source.capture_config.get("cdc_ingestion_enabled"):
            raise ValueError("CDC ingestion was not explicitly enabled for this source.")
        checkpoint = (await self.db.execute(select(CdcCheckpoint).where(CdcCheckpoint.source_id == source_id).with_for_update())).scalars().first()
        report = validate_cdc_batch(events, checkpoint.acknowledged_lsn if checkpoint else None)
        if checkpoint is None:
            checkpoint = CdcCheckpoint(workspace_id=workspace_id, source_id=source_id, accepted_event_count=0)
            self.db.add(checkpoint)
        checkpoint.acknowledged_lsn = report["acknowledgement_lsn"]
        checkpoint.accepted_event_count += report["accepted_count"]
        await self.db.flush()
        self._record_audit(
            user, workspace_id, "cdc_events.accepted", "metric_source", source.id,
            {"accepted_count": report["accepted_count"]},
        )
        return {"checkpoint_lsn": checkpoint.acknowledged_lsn, **report}

    async def cdc_checkpoint_for_user(
        self, user: User, workspace_id: UUID, source_id: UUID
    ) -> dict[str, Any]:
        """Return bounded CDC acknowledgement metadata for one owned source.

        This endpoint exposes no raw event payload, source credentials, WAL
        connection data, or replication-slot controls. It is deliberately a
        read-only audit view of the explicit ingestion boundary.
        """
        await self._owned_workspace(user, workspace_id)
        source = await self.db.get(MetricSource, source_id)
        if source is None or source.workspace_id != workspace_id or source.source_type != "postgresql":
            raise LookupError("PostgreSQL source not found")
        checkpoint = (
            await self.db.execute(
                select(CdcCheckpoint).where(CdcCheckpoint.source_id == source_id)
            )
        ).scalars().one_or_none()
        return {
            "source_id": str(source.id),
            "ingestion_enabled": bool(source.capture_config.get("cdc_ingestion_enabled")),
            "checkpoint_lsn": checkpoint.acknowledged_lsn if checkpoint else None,
            "accepted_event_count": checkpoint.accepted_event_count if checkpoint else 0,
            "updated_at": checkpoint.updated_at.isoformat() if checkpoint else None,
        }

    async def discover_postgres_tables(
        self, user: User, workspace_id: UUID, connection_id: UUID
    ) -> list[dict[str, Any]]:
        """Discover capture-compatible tables for an owned PostgreSQL connection.

        The decrypted DSN stays inside the service and is never persisted in a
        job payload or returned to the caller.
        """
        await self._owned_workspace(user, workspace_id)
        connection = await ConnectionService(self.db).get_connection(connection_id, user.id)
        if connection is None or connection.db_type.lower() not in {"postgres", "postgresql"}:
            raise LookupError("A readable PostgreSQL connection is required.")
        settings = get_settings()
        limits = CaptureLimits(
            batch_rows=settings.metrictrace_capture_batch_rows,
            max_tables=settings.metrictrace_capture_max_tables,
            max_rows=settings.metrictrace_capture_max_rows,
            max_bytes=settings.metrictrace_capture_max_bytes,
            timeout_seconds=settings.metrictrace_capture_timeout_seconds,
        )
        capture = PostgresSnapshotCapture(snapshot_store_from_settings(settings), limits)
        return await capture.discover_tables(ConnectionService(self.db).build_connection_string(connection))

    async def small_durable_capture_availability(self, user: User, workspace_id: UUID) -> dict[str, bool]:
        """Expose only the operator switch and the caller's own role after scope verification."""
        await self._owned_workspace(user, workspace_id)
        role = (await self.db.execute(
            select(WorkspaceMember.role).where(
                WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user.id
            )
        )).scalar_one_or_none()
        return {
            "operator_enabled": bool(get_settings().metrictrace_small_durable_capture_enabled),
            "workspace_owner": role == "owner",
        }

    async def sources_for_user(self, user: User, workspace_id: UUID) -> list[dict[str, Any]]:
        """List source metadata and capture history without disclosing credentials."""
        await self._owned_workspace(user, workspace_id)
        sources = list(
            (
                await self.db.execute(
                    select(MetricSource)
                    .where(MetricSource.workspace_id == workspace_id)
                    .order_by(MetricSource.created_at.desc())
                )
            ).scalars()
        )
        if not sources:
            return []
        source_ids = [source.id for source in sources]
        versions = list(
            (
                await self.db.execute(
                    select(DatasetVersion)
                    .where(DatasetVersion.source_id.in_(source_ids), DatasetVersion.status == "ready")
                    .order_by(DatasetVersion.captured_at.desc())
                )
            ).scalars()
        )
        by_source: dict[UUID, list[DatasetVersion]] = {source_id: [] for source_id in source_ids}
        for version in versions:
            by_source[version.source_id].append(version)
        return [
            {
                "id": str(source.id),
                "name": source.name,
                "source_type": source.source_type,
                "connection_id": str(source.connection_id) if source.connection_id else None,
                "capture_status": source.capture_status,
                "tables": source.capture_config.get("tables", []),
                "schedule_seconds": source.capture_config.get("schedule_seconds"),
                "durable_small_store": source.capture_config.get("durable_small_store") is True,
                "version_count": len(by_source[source.id]),
                "latest_version_id": str(by_source[source.id][0].id) if by_source[source.id] else None,
                "latest_captured_at": by_source[source.id][0].captured_at.isoformat() if by_source[source.id] else None,
            }
            for source in sources
        ]

    async def source_versions_for_user(
        self,
        user: User,
        workspace_id: UUID,
        source_id: UUID,
        *,
        known_at: datetime | None = None,
        source_observed_at: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Return bitemporal evidence for immutable versions of one owned source.

        The storage manifest URI and the source connection configuration are
        intentionally omitted: callers receive only identifiers and immutable
        evidence suitable for selecting or auditing a historical version.
        """
        await self._owned_workspace(user, workspace_id)
        source = (
            await self.db.execute(
                select(MetricSource).where(
                    MetricSource.id == source_id,
                    MetricSource.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if source is None:
            raise LookupError("Metric source not found")
        query = select(DatasetVersion).where(
            DatasetVersion.source_id == source_id,
            DatasetVersion.status == "ready",
        )
        if known_at is not None:
            query = query.where(DatasetVersion.knowledge_recorded_at <= known_at)
        if source_observed_at is not None:
            query = query.where(
                DatasetVersion.source_snapshot_at.is_not(None),
                DatasetVersion.source_snapshot_at <= source_observed_at,
            )
        versions = list(
            (await self.db.execute(query.order_by(DatasetVersion.captured_at.desc()))).scalars()
        )
        return [self._source_version_read(version) for version in versions]

    @staticmethod
    def _source_version_read(version: DatasetVersion) -> dict[str, Any]:
        return {
            "id": str(version.id),
            "parent_version_id": str(version.parent_version_id) if version.parent_version_id else None,
            "captured_at": version.captured_at.isoformat(),
            "source_snapshot_at": version.source_snapshot_at.isoformat()
            if version.source_snapshot_at
            else None,
            "knowledge_recorded_at": version.knowledge_recorded_at.isoformat(),
            "temporal_summary": version.temporal_summary,
            "content_hash": version.content_hash,
            "row_count": version.row_count,
            "byte_size": version.byte_size,
            "consistency_level": version.consistency_level,
            "storage_backend": version.storage_backend or "legacy_unspecified",
        }

    async def export_local_dataset_version(self, user: User, workspace_id: UUID, source_id: UUID, version_id: UUID) -> bytes:
        """Owner-only read of already captured local bytes; no capture or provider call."""
        from app.infrastructure.storage.local_export import export_local_snapshot, SnapshotExportUnavailable
        await self._workspace_owner(user, workspace_id)
        row = (await self.db.execute(
            select(DatasetVersion, MetricSource)
            .join(MetricSource, DatasetVersion.source_id == MetricSource.id)
            .where(DatasetVersion.id == version_id, DatasetVersion.source_id == source_id,
                   DatasetVersion.status == "ready", MetricSource.workspace_id == workspace_id)
        )).first()
        if row is None:
            raise LookupError("Ready snapshot not found in this workspace")
        version, source = row
        if version.storage_backend == durable_small.BACKEND:
            try:
                prepared = await durable_small.load_objects(self.db, workspace_id, version)
                return durable_small.archive_objects(workspace_id, version, prepared)
            except durable_small.DurableSnapshotError as exc:
                raise SnapshotExportUnavailable("Retained durable snapshot evidence is unavailable or invalid.") from exc
        if version.storage_backend is not None:
            raise SnapshotExportUnavailable("Unknown retained snapshot storage policy.")
        settings = get_settings()
        if source.source_type == "postgresql" and settings.historical_storage_backend != "local":
            raise SnapshotExportUnavailable("PostgreSQL snapshot export is available only for the configured local store.")
        return export_local_snapshot(settings.historical_storage_dir, workspace_id, source_id, version_id,
                                     source.source_type, version.manifest_uri, version.content_hash,
                                     version.byte_size, version.row_count)

    async def compare_dataset_versions(
        self,
        user: User,
        workspace_id: UUID,
        old_version_id: UUID,
        new_version_id: UUID,
        key_columns: list[str],
        *,
        old_table: CaptureTable | None = None,
        new_table: CaptureTable | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Run the shared Dataset Diff engine over two owned immutable versions.

        API callers provide version IDs and optional catalog table identities,
        never a local path or storage key.  Multi-table PostgreSQL snapshots
        require explicit table selections so data from unrelated tables cannot
        be compared accidentally.
        """
        workspace = await self._owned_workspace(user, workspace_id)
        versions = await self.db.execute(
            select(DatasetVersion, MetricSource)
            .join(MetricSource, DatasetVersion.source_id == MetricSource.id)
            .where(
                DatasetVersion.id.in_([old_version_id, new_version_id]),
                DatasetVersion.status == "ready",
                MetricSource.workspace_id == workspace.id,
            )
        )
        owned_versions = {version.id: version for version, _ in versions.all()}
        if set(owned_versions) != {old_version_id, new_version_id}:
            raise LookupError("One or more dataset versions are unavailable in this workspace")

        with tempfile.TemporaryDirectory(prefix="metrictrace-diff-") as raw_temp:
            temp_dir = Path(raw_temp)
            old_path, old_identity = self._materialize_diff_object(
                await self._store_for_version(workspace.id, owned_versions[old_version_id]), workspace.id, owned_versions[old_version_id], old_table, temp_dir, "old"
            )
            # If the caller selected only one capture table, compare the same
            # table identity in the newer snapshot by default.
            effective_new_table = new_table or old_table
            new_path, new_identity = self._materialize_diff_object(
                await self._store_for_version(workspace.id, owned_versions[new_version_id]), workspace.id, owned_versions[new_version_id], effective_new_table, temp_dir, "new"
            )
            report = compare_datasets(
                str(old_path),
                str(new_path),
                key_columns=key_columns,
                limit=limit,
                offset=offset,
                allowed_roots=(str(temp_dir),),
            )
        return {
            "old_version_id": str(old_version_id),
            "new_version_id": str(new_version_id),
            "old_table": old_identity,
            "new_table": new_identity,
            "comparison": report,
        }

    async def check_sql_regression_for_version(
        self,
        user: User,
        workspace_id: UUID,
        dataset_version_id: UUID,
        baseline_sql: str,
        candidate_sql: str,
        *,
        table: CaptureTable | None = None,
        max_absolute_difference: str | None = None,
        max_percent_difference: str | None = None,
        parameters: dict[str, object] | None = None,
    ) -> dict[str, Any]:
        """Run the shared SQL regression engine against one owned snapshot."""
        workspace = await self._workspace_writer(user, workspace_id)
        version_result = await self.db.execute(
            select(DatasetVersion)
            .join(MetricSource, DatasetVersion.source_id == MetricSource.id)
            .where(
                DatasetVersion.id == dataset_version_id,
                DatasetVersion.status == "ready",
                MetricSource.workspace_id == workspace.id,
            )
        )
        version = version_result.scalars().first()
        if version is None:
            raise LookupError("Dataset version is unavailable in this workspace")
        store = await self._store_for_version(workspace.id, version)
        with tempfile.TemporaryDirectory(prefix="metrictrace-regression-") as raw_temp:
            temp_dir = Path(raw_temp)
            dataset_path, table_identity = self._materialize_diff_object(
                store, workspace.id, version, table, temp_dir, "dataset"
            )
            report = check_sql_regression(
                str(dataset_path),
                baseline_sql,
                candidate_sql,
                max_absolute_difference=max_absolute_difference,
                max_percent_difference=max_percent_difference,
                parameters=parameters,
                allowed_roots=(str(temp_dir),),
            )
        return {
            "dataset_version_id": str(dataset_version_id),
            "table": table_identity,
            "regression": report,
        }

    async def audit_sql_joins_for_version(
        self, user: User, workspace_id: UUID, dataset_version_id: UUID, sql: str
    ) -> dict[str, Any]:
        """Profile supported joins over one tenant-owned immutable snapshot."""
        workspace = await self._workspace_writer(user, workspace_id)
        version_result = await self.db.execute(
            select(DatasetVersion)
            .join(MetricSource, DatasetVersion.source_id == MetricSource.id)
            .where(
                DatasetVersion.id == dataset_version_id,
                DatasetVersion.status == "ready",
                MetricSource.workspace_id == workspace.id,
            )
        )
        version = version_result.scalars().first()
        if version is None:
            raise LookupError("Dataset version is unavailable in this workspace")
        store = await self._store_for_version(workspace.id, version)
        with tempfile.TemporaryDirectory(prefix="metrictrace-join-audit-") as raw_temp:
            temp_dir = Path(raw_temp)
            datasets, table_identities = self._materialize_join_objects(store, workspace.id, version, temp_dir)
            report = audit_sql_joins(datasets, sql, allowed_roots=(str(temp_dir),))
        return {
            "dataset_version_id": str(dataset_version_id),
            "tables": table_identities,
            "audit": report,
        }

    async def create_contract(
        self, user: User, workspace_id: UUID, name: str, contracts: list[dict[str, Any]]
    ) -> MetricContract:
        """Create a new immutable definition version for a tenant-owned contract."""
        workspace = await self._workspace_writer(user, workspace_id)
        if not contracts or any(not isinstance(contract, dict) for contract in contracts):
            raise ContractError("A contract definition must contain one or more objects.")
        canonical = json.dumps(contracts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        next_version = (
            await self.db.execute(
                select(func.max(MetricContract.version)).where(
                    MetricContract.workspace_id == workspace.id, MetricContract.name == name
                )
            )
        ).scalar_one_or_none()
        contract = MetricContract(
            workspace_id=workspace.id,
            name=name,
            version=(next_version or 0) + 1,
            contracts=json.loads(canonical),
            definition_hash=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        )
        self.db.add(contract)
        await self.db.flush()
        self._record_audit(
            user, workspace.id, "contract.created", "metric_contract", contract.id,
            {"version": contract.version, "definition_hash": contract.definition_hash},
        )
        return contract

    async def contracts_for_user(self, user: User, workspace_id: UUID) -> list[dict[str, Any]]:
        """List exact definition versions and their most recent durable evaluation."""
        await self._owned_workspace(user, workspace_id)
        contracts = list(
            (
                await self.db.execute(
                    select(MetricContract)
                    .where(MetricContract.workspace_id == workspace_id)
                    .order_by(MetricContract.name, MetricContract.version.desc())
                )
            ).scalars()
        )
        if not contracts:
            return []
        latest_rows = list(
            (
                await self.db.execute(
                    select(ContractEvaluation)
                    .where(ContractEvaluation.contract_id.in_([contract.id for contract in contracts]))
                    .order_by(ContractEvaluation.created_at.desc())
                )
            ).scalars()
        )
        latest: dict[UUID, ContractEvaluation] = {}
        for evaluation in latest_rows:
            latest.setdefault(evaluation.contract_id, evaluation)
        return [
            self._contract_read(contract, latest.get(contract.id))
            for contract in contracts
        ]

    async def evaluate_contract_for_version(
        self, user: User, workspace_id: UUID, contract_id: UUID, dataset_version_id: UUID
    ) -> dict[str, Any]:
        """Persist shared-engine evaluation evidence for one authorized snapshot."""
        workspace = await self._workspace_writer(user, workspace_id)
        contract = await self.db.get(MetricContract, contract_id)
        if contract is None or contract.workspace_id != workspace.id:
            raise LookupError("Contract definition is unavailable in this workspace")
        version = (
            await self.db.execute(
                select(DatasetVersion)
                .join(MetricSource, DatasetVersion.source_id == MetricSource.id)
                .where(
                    DatasetVersion.id == dataset_version_id,
                    DatasetVersion.status == "ready",
                    MetricSource.workspace_id == workspace.id,
                )
            )
        ).scalars().first()
        if version is None:
            raise LookupError("Dataset version is unavailable in this workspace")
        store = await self._store_for_version(workspace.id, version)
        try:
            with tempfile.TemporaryDirectory(prefix="metrictrace-contract-") as raw_temp:
                temp_dir = Path(raw_temp)
                datasets, table_identities = self._materialize_join_objects(store, workspace.id, version, temp_dir)
                report = evaluate_contracts(datasets, contract.contracts, allowed_roots=(str(temp_dir),))
        except JoinAuditError as exc:
            raise ContractError(str(exc)) from exc
        mandatory_errors = any(
            outcome["severity"] == "error" and outcome["status"] == ERROR
            for outcome in report["outcomes"]
        )
        evaluation_status = PASS if report["summary"]["mandatory_passed"] else (ERROR if mandatory_errors else "FAIL")
        input_fingerprint = hashlib.sha256(
            json.dumps(
                {
                    "contract_hash": contract.definition_hash,
                    "dataset_content_hash": version.content_hash,
                    "outcomes": report["outcomes"],
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        evidence = {
            "format_version": 1,
            "dataset_version_id": str(version.id),
            "dataset_content_hash": version.content_hash,
            "tables": table_identities,
            "report": report,
        }
        evaluation = ContractEvaluation(
            workspace_id=workspace.id,
            contract_id=contract.id,
            dataset_version_id=version.id,
            status=evaluation_status,
            input_fingerprint=input_fingerprint,
            report=evidence,
        )
        self.db.add(evaluation)
        if evaluation_status != PASS:
            incident_evidence = {"kind": "contract_evaluation", "evaluation_fingerprint": input_fingerprint, "status": evaluation_status}
            incident_fingerprint = hashlib.sha256(json.dumps(incident_evidence, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            incident = (await self.db.execute(select(MetricIncident).where(MetricIncident.workspace_id == workspace.id, MetricIncident.evidence_fingerprint == incident_fingerprint))).scalars().first()
            if incident is None:
                self.db.add(MetricIncident(workspace_id=workspace.id, title=f"Contract evaluation {evaluation_status.lower()}", evidence_fingerprint=incident_fingerprint, evidence=incident_evidence))
            elif incident.status == "RESOLVED":
                incident.status = "REOPENED"
        await self.db.flush()
        self._record_audit(
            user, workspace.id, "contract.evaluated", "contract_evaluation", evaluation.id,
            {"contract_id": str(contract.id), "dataset_version_id": str(version.id), "status": evaluation.status, "input_fingerprint": input_fingerprint},
        )
        return {"contract": self._contract_read(contract), "evaluation": self._evaluation_read(evaluation)}

    async def create_regression_policy(
        self, user: User, workspace_id: UUID, name: str, max_absolute_difference: str | None,
        max_percent_difference: str | None, required_contract_id: UUID | None,
    ) -> RegressionPolicy:
        """Version a gate policy before it can approve any shadow execution."""
        workspace = await self._workspace_writer(user, workspace_id)
        if max_absolute_difference is None and max_percent_difference is None:
            raise ValueError("A regression policy requires an absolute or percentage gate.")
        contract = None
        if required_contract_id:
            contract = await self.db.get(MetricContract, required_contract_id)
            if contract is None or contract.workspace_id != workspace.id:
                raise LookupError("Required contract is unavailable in this workspace")
        # Reuse the shared parser so invalid numeric gate values fail before persistence.
        validate_regression_thresholds(max_absolute_difference, max_percent_difference)
        version = (
            await self.db.execute(select(func.max(RegressionPolicy.version)).where(
                RegressionPolicy.workspace_id == workspace.id, RegressionPolicy.name == name
            ))
        ).scalar_one_or_none()
        canonical = {"absolute": max_absolute_difference, "percent": max_percent_difference, "contract": str(required_contract_id) if required_contract_id else None}
        policy = RegressionPolicy(
            workspace_id=workspace.id, name=name, version=(version or 0) + 1,
            max_absolute_difference=max_absolute_difference, max_percent_difference=max_percent_difference,
            required_contract_id=required_contract_id,
            definition_hash=hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        )
        self.db.add(policy)
        await self.db.flush()
        self._record_audit(
            user, workspace.id, "regression_policy.created", "regression_policy", policy.id,
            {"version": policy.version, "definition_hash": policy.definition_hash, "requires_contract": required_contract_id is not None},
        )
        return policy

    async def execute_shadow_run(
        self, user: User, workspace_id: UUID, policy_id: UUID, baseline_definition_id: UUID,
        candidate_definition_id: UUID, dataset_version_id: UUID, table: CaptureTable | None = None,
    ) -> dict[str, Any]:
        """Run and persist one candidate gate against exact tenant-owned evidence."""
        workspace = await self._workspace_writer(user, workspace_id)
        policy = await self.db.get(RegressionPolicy, policy_id)
        if policy is None or policy.workspace_id != workspace.id:
            raise LookupError("Regression policy is unavailable in this workspace")
        definitions = {item.id: item for item in (await self.db.execute(
            select(MetricDefinition).join(Metric).where(
                MetricDefinition.id.in_([baseline_definition_id, candidate_definition_id]), Metric.workspace_id == workspace.id
            )
        )).scalars()}
        if set(definitions) != {baseline_definition_id, candidate_definition_id}:
            raise LookupError("Metric definitions are unavailable in this workspace")
        if definitions[baseline_definition_id].metric_id != definitions[candidate_definition_id].metric_id:
            raise ValueError("Shadow definitions must belong to the same metric")
        dataset = (await self.db.execute(select(DatasetVersion).join(MetricSource).where(
            DatasetVersion.id == dataset_version_id, DatasetVersion.status == "ready", MetricSource.workspace_id == workspace.id
        ))).scalars().first()
        if dataset is None:
            raise LookupError("Dataset version is unavailable in this workspace")
        store = await self._store_for_version(workspace.id, dataset)
        with tempfile.TemporaryDirectory(prefix="metrictrace-shadow-") as raw_temp:
            temp_dir = Path(raw_temp)
            path, identity = self._materialize_diff_object(store, workspace.id, dataset, table, temp_dir, "dataset")
            regression = check_sql_regression(
                str(path), definitions[baseline_definition_id].sql, definitions[candidate_definition_id].sql,
                max_absolute_difference=policy.max_absolute_difference,
                max_percent_difference=policy.max_percent_difference, allowed_roots=(str(temp_dir),),
            )
            contract_report = None
            if policy.required_contract_id:
                contract = await self.db.get(MetricContract, policy.required_contract_id)
                if contract is None or contract.workspace_id != workspace.id:
                    raise LookupError("Required contract is unavailable in this workspace")
                sql_name = str(identity["table"]).lower() if identity else "source_data"
                contract_report = evaluate_contracts(
                    {sql_name: str(path)}, contract.contracts, allowed_roots=(str(temp_dir),)
                )
        contract_status = PASS if not contract_report or contract_report["summary"]["mandatory_passed"] else "FAIL"
        status = PASS if regression["status"] == PASS and contract_status == PASS else "FAIL"
        report = {
            "dataset_table": identity,
            "dataset_content_hash": dataset.content_hash,
            "regression": regression,
            "required_contract": (
                {
                    "id": str(policy.required_contract_id),
                    "definition_hash": contract.definition_hash,
                    "report": contract_report,
                } if contract_report else None
            ),
            "policy_hash": policy.definition_hash,
        }
        fingerprint = hashlib.sha256(json.dumps({"policy": policy.definition_hash, "dataset": dataset.content_hash, "baseline": definitions[baseline_definition_id].normalized_sql_hash, "candidate": definitions[candidate_definition_id].normalized_sql_hash, "report": report}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        shadow = ShadowExecution(workspace_id=workspace.id, policy_id=policy.id, baseline_definition_id=baseline_definition_id, candidate_definition_id=candidate_definition_id, dataset_version_id=dataset.id, status=status, input_fingerprint=fingerprint, report=report)
        self.db.add(shadow)
        if status != PASS:
            incident_evidence = {"kind": "shadow_execution", "shadow_fingerprint": fingerprint, "status": status}
            incident_fingerprint = hashlib.sha256(json.dumps(incident_evidence, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            incident = (await self.db.execute(select(MetricIncident).where(MetricIncident.workspace_id == workspace.id, MetricIncident.evidence_fingerprint == incident_fingerprint))).scalars().first()
            if incident is None:
                self.db.add(MetricIncident(workspace_id=workspace.id, title="Shadow regression gate failed", evidence_fingerprint=incident_fingerprint, evidence=incident_evidence))
            elif incident.status == "RESOLVED":
                incident.status = "REOPENED"
        await self.db.flush()
        self._record_audit(
            user, workspace.id, "shadow_execution.completed", "shadow_execution", shadow.id,
            {"policy_id": str(policy.id), "dataset_version_id": str(dataset.id), "status": status, "input_fingerprint": fingerprint},
        )
        return {"id": str(shadow.id), "status": shadow.status, "policy_id": str(policy.id), "input_fingerprint": fingerprint, "report": report}

    async def promote_metric_definition(
        self, user: User, workspace_id: UUID, candidate_definition_id: UUID, shadow_execution_id: UUID
    ) -> dict[str, str | None]:
        """Activate a candidate only when its immutable PASS evidence remains current.

        The definition, policy, optional contract, and snapshot IDs are all read
        from the one-use shadow record rather than trusting client-supplied
        copies. The active-state change and its receipt share the request
        transaction.
        """
        workspace = await self._workspace_owner(user, workspace_id)
        shadow = await self.db.get(ShadowExecution, shadow_execution_id, with_for_update=True)
        if shadow is None or shadow.workspace_id != workspace.id:
            raise LookupError("Shadow execution is unavailable in this workspace")
        if shadow.status != PASS or shadow.candidate_definition_id != candidate_definition_id:
            raise ValueError("A matching PASS shadow execution is required for promotion.")
        existing = (
            await self.db.execute(select(MetricPromotion.id).where(MetricPromotion.shadow_execution_id == shadow.id))
        ).scalar_one_or_none()
        if existing:
            raise ValueError("This shadow execution has already authorized a promotion.")
        policy = await self.db.get(RegressionPolicy, shadow.policy_id)
        candidate = await self.db.get(MetricDefinition, candidate_definition_id, with_for_update=True)
        dataset = await self.db.get(DatasetVersion, shadow.dataset_version_id)
        if policy is None or candidate is None or dataset is None:
            raise ValueError("Promotion evidence is stale because a required binding is unavailable.")
        if candidate.lifecycle_state != "candidate":
            raise ValueError("Promotion evidence is stale because the definition is no longer a candidate.")
        metric = await self.db.get(Metric, candidate.metric_id)
        if metric is None or metric.workspace_id != workspace.id:
            raise LookupError("Candidate definition is unavailable in this workspace")
        report = shadow.report
        if report.get("policy_hash") != policy.definition_hash or report.get("regression", {}).get("status") != PASS:
            raise ValueError("Promotion evidence is stale because the regression policy binding changed.")
        if dataset.content_hash != report.get("dataset_content_hash"):
            raise ValueError("Promotion evidence is stale because the dataset binding changed.")
        required_contract = report.get("required_contract")
        if policy.required_contract_id:
            contract = await self.db.get(MetricContract, policy.required_contract_id)
            if not contract or not required_contract or required_contract.get("id") != str(contract.id) or required_contract.get("definition_hash") != contract.definition_hash:
                raise ValueError("Promotion evidence is stale because the contract binding changed.")
            if not required_contract["report"]["summary"]["mandatory_passed"]:
                raise ValueError("Promotion evidence does not satisfy the required contract.")
        elif required_contract is not None:
            raise ValueError("Promotion evidence is stale because its contract policy binding changed.")
        active_definitions = list((await self.db.execute(
            select(MetricDefinition).where(
                MetricDefinition.metric_id == metric.id,
                MetricDefinition.lifecycle_state == "active",
            ).with_for_update()
        )).scalars())
        for definition in active_definitions:
            definition.lifecycle_state = "superseded"
        candidate.lifecycle_state = "active"
        promotion = MetricPromotion(
            workspace_id=workspace.id,
            metric_id=metric.id,
            candidate_definition_id=candidate.id,
            previous_definition_id=active_definitions[0].id if active_definitions else None,
            shadow_execution_id=shadow.id,
            evidence_fingerprint=shadow.input_fingerprint,
        )
        self.db.add(promotion)
        await self.db.flush()
        self._record_audit(
            user, workspace.id, "metric_definition.promoted", "metric_promotion", promotion.id,
            {"candidate_definition_id": str(candidate.id), "shadow_execution_id": str(shadow.id), "evidence_fingerprint": promotion.evidence_fingerprint},
        )
        return {
            "promotion_id": str(promotion.id),
            "candidate_definition_id": str(candidate.id),
            "previous_definition_id": str(active_definitions[0].id) if active_definitions else None,
            "evidence_fingerprint": promotion.evidence_fingerprint,
        }

    async def create_decision_receipt(self, user: User, replay_id: UUID) -> dict[str, Any]:
        """Persist exact completed replay evidence with a canonical integrity digest."""
        replay = await self.db.get(ReplayJob, replay_id)
        if replay is None:
            raise LookupError("Replay not found")
        await self._workspace_writer(user, replay.workspace_id)
        existing = (await self.db.execute(select(DecisionReceipt).where(DecisionReceipt.replay_job_id == replay.id))).scalars().first()
        if existing:
            return await self._receipt_read(existing)
        if replay.status != "completed" or not replay.attribution:
            raise ValueError("A decision receipt requires a completed reconciled replay.")
        rows = list((await self.db.execute(
            select(ReplayCell, MetricDefinition, DatasetVersion)
            .join(MetricDefinition, ReplayCell.definition_id == MetricDefinition.id)
            .join(DatasetVersion, ReplayCell.dataset_version_id == DatasetVersion.id)
            .where(ReplayCell.replay_job_id == replay.id)
        )).all())
        if len(rows) != 4 or any(cell.status != "completed" for cell, _, _ in rows):
            raise ValueError("A decision receipt requires four completed replay cells.")
        dataset_ids = {dataset.id for _, _, dataset in rows}
        evaluation_rows = list((await self.db.execute(
            select(ContractEvaluation, MetricContract)
            .join(MetricContract, ContractEvaluation.contract_id == MetricContract.id)
            .where(
                ContractEvaluation.workspace_id == replay.workspace_id,
                ContractEvaluation.dataset_version_id.in_(dataset_ids),
            )
            .order_by(ContractEvaluation.created_at.desc())
        )).all())
        latest_evaluations: dict[tuple[UUID, UUID], tuple[ContractEvaluation, MetricContract]] = {}
        for evaluation, contract in evaluation_rows:
            latest_evaluations.setdefault((evaluation.contract_id, evaluation.dataset_version_id), (evaluation, contract))
        contract_outcomes = [
            {
                "contract_id": str(contract.id),
                "definition_hash": contract.definition_hash,
                "dataset_version_id": str(evaluation.dataset_version_id),
                "status": evaluation.status,
                "input_fingerprint": evaluation.input_fingerprint,
                "outcomes": evaluation.report.get("report", {}).get("outcomes", []),
                "evaluated_at": evaluation.created_at.isoformat(),
            }
            for evaluation, contract in latest_evaluations.values()
        ]
        metric = await self.db.get(Metric, rows[0][1].metric_id)
        metric_scope = decode_scope(metric.description) if metric else None
        def receipt_time(value):
            if value is None:
                return None
            # SQLite test storage drops timezone; DB model timestamps are UTC.
            return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()
        payload = create_platform_decision_receipt({
            "schema_version": "1.0", "scope": "platform_four_way_replay", "replay_id": str(replay.id),
            "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "attribution": replay.attribution,
            **({"metric_scope": metric_scope} if metric_scope else {}),
            "cells": {cell.label: {"result": cell.result_text, "duration_ms": cell.duration_ms, "execution_fingerprint": cell.execution_fingerprint, "definition": {"id": str(definition.id), "sql_hash": definition.normalized_sql_hash, **({"metric_id": str(definition.metric_id), "unit": definition.unit, "currency": definition.currency} if metric_scope else {})}, "dataset": {"id": str(dataset.id), "content_hash": dataset.content_hash, "manifest_hash": dataset.content_hash, **({"source_id": str(dataset.source_id), "captured_at": receipt_time(dataset.captured_at), "source_snapshot_at": receipt_time(dataset.source_snapshot_at)} if metric_scope else {})}} for cell, definition, dataset in rows},
            "contract_outcomes": contract_outcomes,
            "limitations": ["Receipt integrity is not an authenticated signature.", "Contract outcomes include only evaluations persisted before this receipt was created."],
        })
        receipt = DecisionReceipt(workspace_id=replay.workspace_id, replay_job_id=replay.id, integrity_sha256=payload["integrity_sha256"], payload=payload)
        self.db.add(receipt)
        await self.db.flush()
        self._record_audit(
            user, replay.workspace_id, "decision_receipt.created", "decision_receipt", receipt.id,
            {"replay_id": str(replay.id), "integrity_sha256": receipt.integrity_sha256},
        )
        return await self._receipt_read(receipt)

    async def decision_receipt_for_user(self, user: User, receipt_id: UUID) -> dict[str, Any]:
        receipt = await self.db.get(DecisionReceipt, receipt_id)
        if receipt is None:
            raise LookupError("Decision receipt not found")
        await self._owned_workspace(user, receipt.workspace_id)
        return await self._receipt_read(receipt)

    async def decision_receipt_investigation_for_user(
        self, user: User, receipt_id: UUID
    ) -> dict[str, Any]:
        """Produce a deterministic, tenant-authorized brief from persisted evidence."""
        receipt = await self.decision_receipt_for_user(user, receipt_id)
        investigation = generate_platform_investigation_report(receipt["receipt"])
        return {
            "receipt_id": receipt["id"],
            "evidence_availability": receipt["evidence_availability"],
            "investigation": investigation,
        }

    async def decision_receipt_investigation_plan_for_user(
        self, user: User, receipt_id: UUID, question: str | None = None
    ) -> dict[str, Any]:
        """Plan read-only evidence checks without executing them or calling an AI service."""
        receipt = await self.decision_receipt_for_user(user, receipt_id)
        plan = build_platform_investigation_plan(receipt["receipt"], question)
        return {
            "receipt_id": receipt["id"],
            "evidence_availability": receipt["evidence_availability"],
            "plan": plan,
        }

    async def _receipt_read(self, receipt: DecisionReceipt) -> dict[str, Any]:
        cells = receipt.payload.get("cells", {})
        if not isinstance(cells, dict):
            cells = {}
        dataset_ids: set[UUID] = set()
        definition_ids: set[UUID] = set()
        for cell in cells.values():
            if not isinstance(cell, dict):
                continue
            for target, values in ((dataset_ids, cell.get("dataset")), (definition_ids, cell.get("definition"))):
                if isinstance(values, dict):
                    try:
                        target.add(UUID(str(values.get("id"))))
                    except (TypeError, ValueError):
                        continue
        datasets = {item.id: item for item in (await self.db.execute(select(DatasetVersion).where(DatasetVersion.id.in_(dataset_ids)))).scalars()} if dataset_ids else {}
        definitions = {item.id: item for item in (await self.db.execute(select(MetricDefinition).where(MetricDefinition.id.in_(definition_ids)))).scalars()} if definition_ids else {}
        evidence: list[dict[str, str]] = []
        for label, cell in cells.items():
            if not isinstance(cell, dict):
                continue
            for kind, records, expected_key in (("dataset", datasets, "content_hash"), ("definition", definitions, "sql_hash")):
                item = cell.get(kind, {})
                try:
                    item_id = UUID(str(item.get("id"))) if isinstance(item, dict) else None
                except (TypeError, ValueError):
                    item_id = None
                record = records.get(item_id)
                expected = item.get(expected_key) if isinstance(item, dict) else None
                actual = record.content_hash if kind == "dataset" and record else record.normalized_sql_hash if record else None
                state = "AVAILABLE" if record and expected == actual else "MISSING" if record is None else "HASH_MISMATCH"
                evidence.append({"cell": str(label), "kind": kind, "state": state})
        return {
            "id": str(receipt.id), "replay_id": str(receipt.replay_job_id), "integrity_sha256": receipt.integrity_sha256,
            "created_at": receipt.created_at.isoformat(), "receipt": receipt.payload,
            "verification": verify_platform_decision_receipt(receipt.payload),
            "evidence_availability": {"status": "AVAILABLE" if evidence and all(item["state"] == "AVAILABLE" for item in evidence) else "MISSING_EVIDENCE", "items": evidence, "note": "Availability reflects retained platform metadata; it does not prove source-system retention or custody."},
        }

    @staticmethod
    def _contract_read(contract: MetricContract, evaluation: ContractEvaluation | None = None) -> dict[str, Any]:
        return {
            "id": str(contract.id),
            "name": contract.name,
            "version": contract.version,
            "definition_hash": contract.definition_hash,
            "contracts": contract.contracts,
            "created_at": contract.created_at.isoformat(),
            "latest_evaluation": MetricTraceService._evaluation_read(evaluation) if evaluation else None,
        }

    @staticmethod
    def _evaluation_read(evaluation: ContractEvaluation) -> dict[str, Any]:
        return {
            "id": str(evaluation.id),
            "status": evaluation.status,
            "dataset_version_id": str(evaluation.dataset_version_id),
            "input_fingerprint": evaluation.input_fingerprint,
            "report": evaluation.report,
            "created_at": evaluation.created_at.isoformat(),
        }

    async def _store_for_version(self, workspace_id: UUID, version: DatasetVersion):
        if version.storage_backend == durable_small.BACKEND:
            prepared = await durable_small.load_objects(self.db, workspace_id, version)
            return durable_small.ReadOnlyDurableStore(workspace_id, prepared)
        if version.storage_backend is not None:
            raise durable_small.DurableSnapshotError("Snapshot storage provenance is unsupported.")
        # Existing null provenance must retain its pre-upgrade resolver.
        return snapshot_store_from_settings(get_settings())

    @staticmethod
    def _read_verified_snapshot_manifest(
        store: Any, workspace_id: UUID, version: DatasetVersion, error_type: type[Exception]
    ) -> dict[str, Any]:
        """Read a manifest only when it still matches the retained version hash."""
        try:
            raw_manifest = store.read(workspace_id, version.manifest_uri)
            if hashlib.sha256(raw_manifest).hexdigest() != version.content_hash:
                raise ValueError("Dataset version manifest hash does not match retained metadata.")
            manifest = json.loads(raw_manifest)
            if not isinstance(manifest, dict):
                raise ValueError("Dataset version manifest must be an object.")
            return manifest
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise error_type("Dataset version manifest is unavailable or invalid.") from exc

    @staticmethod
    def _materialize_verified_snapshot_object(
        store: Any,
        workspace_id: UUID,
        object_key: str,
        expected_sha256: object,
        destination: Path,
        error_type: type[Exception],
        unavailable_message: str,
    ) -> None:
        if not isinstance(expected_sha256, str) or len(expected_sha256) != 64:
            raise error_type(unavailable_message)
        try:
            body = store.read(workspace_id, object_key)
            if hashlib.sha256(body).hexdigest() != expected_sha256:
                raise ValueError("Snapshot object hash does not match its manifest.")
            destination.write_bytes(body)
        except (OSError, ValueError) as exc:
            raise error_type(unavailable_message) from exc

    @staticmethod
    def _materialize_diff_object(
        store: Any,
        workspace_id: UUID,
        version: DatasetVersion,
        selected_table: CaptureTable | None,
        temp_dir: Path,
        label: str,
    ) -> tuple[Path, dict[str, str] | None]:
        """Resolve exactly one manifest object into a private bounded temp file."""
        manifest = MetricTraceService._read_verified_snapshot_manifest(
            store, workspace_id, version, DatasetDiffError
        )

        object_key: str
        object_sha256: object
        identity: dict[str, str] | None = None
        tables = manifest.get("tables")
        if isinstance(tables, list):
            if selected_table is None:
                if len(tables) != 1:
                    raise DatasetDiffError("A table selection is required for a multi-table dataset version.")
                entry = tables[0]
            else:
                entry = next(
                    (
                        table
                        for table in tables
                        if table.get("schema") == selected_table.schema and table.get("table") == selected_table.table
                    ),
                    None,
                )
                if entry is None:
                    raise DatasetDiffError(f"Selected table {selected_table.identity} is unavailable in this dataset version.")
            object_key = str(entry.get("object", {}).get("key", ""))
            object_sha256 = entry.get("object", {}).get("sha256")
            identity = {"schema": str(entry["schema"]), "table": str(entry["table"])}
        else:
            if selected_table is not None:
                raise DatasetDiffError("This single-table dataset version does not support a table selection.")
            objects = manifest.get("objects")
            if not isinstance(objects, list) or len(objects) != 1:
                raise DatasetDiffError("Dataset version does not contain one comparable Parquet object.")
            relative_key = objects[0].get("key")
            if not isinstance(relative_key, str) or not relative_key.endswith(".parquet"):
                raise DatasetDiffError("Dataset version does not contain a Parquet object.")
            object_key = f"{version.manifest_uri.rsplit('/', 1)[0]}/{relative_key}"
            object_sha256 = objects[0].get("sha256")

        if not object_key.endswith(".parquet"):
            raise DatasetDiffError("Dataset version does not contain a Parquet object.")
        destination = temp_dir / f"{label}.parquet"
        MetricTraceService._materialize_verified_snapshot_object(
            store, workspace_id, object_key, object_sha256, destination,
            DatasetDiffError, "Dataset version object is unavailable."
        )
        return destination, identity

    @staticmethod
    def _materialize_join_objects(
        store: Any, workspace_id: UUID, version: DatasetVersion, temp_dir: Path
    ) -> tuple[dict[str, str], list[dict[str, str]]]:
        """Materialize approved manifest tables with deterministic SQL names."""
        manifest = MetricTraceService._read_verified_snapshot_manifest(
            store, workspace_id, version, JoinAuditError
        )
        datasets: dict[str, str] = {}
        identities: list[dict[str, str]] = []
        entries = manifest.get("tables")
        if isinstance(entries, list):
            for entry in entries:
                schema, table = entry.get("schema"), entry.get("table")
                object_key = entry.get("object", {}).get("key")
                object_sha256 = entry.get("object", {}).get("sha256")
                name = str(table).lower() if isinstance(table, str) else ""
                if not schema or not re.fullmatch(r"[a-z_][a-z0-9_]*",name) or not isinstance(object_key, str) or not object_key.endswith(".parquet"):
                    raise JoinAuditError("Dataset version has an invalid captured-table manifest.")
                if name in datasets:
                    raise JoinAuditError("Captured table names must be unique across schemas for join auditing.")
                destination = temp_dir / f"{name}.parquet"
                MetricTraceService._materialize_verified_snapshot_object(
                    store, workspace_id, object_key, object_sha256, destination,
                    JoinAuditError, f"Captured table {schema}.{table} is unavailable."
                )
                datasets[name] = str(destination)
                identities.append({"schema": str(schema), "table": str(table), "sql_name": name})
        else:
            path, _ = MetricTraceService._materialize_diff_object(store, workspace_id, version, None, temp_dir, "source_data")
            datasets["source_data"] = str(path)
            identities.append({"schema": "", "table": "source_data", "sql_name": "source_data"})
        if not datasets:
            raise JoinAuditError("Dataset version contains no auditable tables.")
        return datasets, identities

    async def enqueue_scheduled_postgres_captures(self, now: datetime | None = None) -> int:
        """Queue due captures using stable time windows as durable idempotency keys.

        The scheduler does not access credentials or source data. Multiple
        scheduler processes can observe the same source; the durable-job
        uniqueness constraint makes a window's capture authoritative once.
        """
        now = now or datetime.now(timezone.utc)
        result = await self.db.execute(
            select(MetricSource).join(DBConnection, MetricSource.connection_id == DBConnection.id).where(
                MetricSource.source_type == "postgresql", DBConnection.is_active.is_(True)
            )
        )
        queue = DurableJobQueue(self.db, get_settings().metrictrace_job_lease_seconds)
        enqueued = 0
        for source in result.scalars():
            interval = source.capture_config.get("schedule_seconds")
            if isinstance(interval, bool) or not isinstance(interval, int) or interval < 300:
                continue
            if source.capture_status in {"queued", "capturing"}:
                continue
            window = int(now.timestamp()) // interval
            job = await queue.enqueue(
                source.workspace_id,
                "SNAPSHOT_CAPTURE",
                {"source_id": str(source.id), "scheduled": True},
                f"scheduled-snapshot-capture:{source.id}:{window}",
                max_attempts=3,
            )
            if job.status == "QUEUED":
                source.capture_status = "queued"
                enqueued += 1
        await self.db.flush()
        return enqueued

    @staticmethod
    def _observation_schedule_read(schedule: MetricObservationSchedule) -> dict[str, Any]:
        return {
            "id": str(schedule.id),
            "workspace_id": str(schedule.workspace_id),
            "definition_id": str(schedule.definition_id),
            "source_id": str(schedule.source_id),
            "interval_seconds": schedule.interval_seconds,
            "is_active": schedule.is_active,
            "last_enqueued_at": schedule.last_enqueued_at.isoformat() if schedule.last_enqueued_at else None,
            "created_at": schedule.created_at.isoformat(),
            "updated_at": schedule.updated_at.isoformat(),
        }

    async def create_observation_schedule(
        self, user: User, workspace_id: UUID, definition_id: UUID, source_id: UUID, interval_seconds: int
    ) -> MetricObservationSchedule:
        """Enable one bounded cadence for a definition against one owned source."""
        if interval_seconds < 300 or interval_seconds > 2_592_000:
            raise ValueError("Observation interval must be between 300 seconds and 30 days.")
        workspace = await self._workspace_writer(user, workspace_id)
        definition = (
            await self.db.execute(
                select(MetricDefinition)
                .join(Metric)
                .where(MetricDefinition.id == definition_id, Metric.workspace_id == workspace.id)
            )
        ).scalars().first()
        source = await self.db.get(MetricSource, source_id)
        if definition is None or source is None or source.workspace_id != workspace.id:
            raise LookupError("Metric definition or data source is unavailable in this workspace")
        schedule = (
            await self.db.execute(
                select(MetricObservationSchedule).where(
                    MetricObservationSchedule.workspace_id == workspace.id,
                    MetricObservationSchedule.definition_id == definition.id,
                    MetricObservationSchedule.source_id == source.id,
                )
            )
        ).scalars().first()
        if schedule is None:
            schedule = MetricObservationSchedule(
                workspace_id=workspace.id,
                definition_id=definition.id,
                source_id=source.id,
                interval_seconds=interval_seconds,
            )
            self.db.add(schedule)
        else:
            schedule.interval_seconds, schedule.is_active = interval_seconds, True
        await self.db.flush()
        self._record_audit(
            user, workspace.id, "observation_schedule.enabled", "metric_observation_schedule", schedule.id,
            {"definition_id": str(definition.id), "source_id": str(source.id), "interval_seconds": interval_seconds},
        )
        return schedule

    async def observation_schedules_for_user(self, user: User, workspace_id: UUID) -> list[dict[str, Any]]:
        workspace = await self._owned_workspace(user, workspace_id)
        schedules = list(
            (
                await self.db.execute(
                    select(MetricObservationSchedule)
                    .where(MetricObservationSchedule.workspace_id == workspace.id)
                    .order_by(MetricObservationSchedule.created_at.desc())
                    .limit(500)
                )
            ).scalars()
        )
        return [self._observation_schedule_read(schedule) for schedule in schedules]

    async def deactivate_observation_schedule(
        self, user: User, workspace_id: UUID, schedule_id: UUID
    ) -> MetricObservationSchedule:
        await self._workspace_writer(user, workspace_id)
        schedule = await self.db.get(MetricObservationSchedule, schedule_id, with_for_update=True)
        if schedule is None or schedule.workspace_id != workspace_id:
            raise LookupError("Metric observation schedule is unavailable in this workspace")
        schedule.is_active = False
        await self.db.flush()
        self._record_audit(
            user, workspace_id, "observation_schedule.disabled", "metric_observation_schedule", schedule.id,
        )
        return schedule

    async def enqueue_scheduled_metric_observations(self, now: datetime | None = None) -> int:
        """Queue due observations against the latest ready immutable version.

        Jobs bind a schedule window and exact dataset version.  Scheduler races
        therefore cannot execute a later snapshot under an earlier window.
        """
        now = now or datetime.now(timezone.utc)
        schedules = list(
            (
                await self.db.execute(
                    select(MetricObservationSchedule).where(MetricObservationSchedule.is_active.is_(True))
                )
            ).scalars()
        )
        queue = DurableJobQueue(self.db, get_settings().metrictrace_job_lease_seconds)
        enqueued = 0
        for schedule in schedules:
            last_enqueued = schedule.last_enqueued_at
            if last_enqueued is not None:
                if last_enqueued.tzinfo is None:
                    last_enqueued = last_enqueued.replace(tzinfo=timezone.utc)
                if now - last_enqueued < timedelta(seconds=schedule.interval_seconds):
                    continue
            version = (
                await self.db.execute(
                    select(DatasetVersion)
                    .where(DatasetVersion.source_id == schedule.source_id, DatasetVersion.status == "ready")
                    .order_by(DatasetVersion.captured_at.desc())
                    .limit(1)
                )
            ).scalars().first()
            if version is None:
                continue
            window = int(now.timestamp()) // schedule.interval_seconds
            idempotency_key = f"scheduled-metric-observation:{schedule.id}:{window}"
            existing = (
                await self.db.execute(
                    select(DurableJob.id).where(
                        DurableJob.workspace_id == schedule.workspace_id,
                        DurableJob.idempotency_key == idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            await queue.enqueue(
                schedule.workspace_id,
                "METRIC_OBSERVATION_EXECUTION",
                {
                    "schedule_id": str(schedule.id),
                    "definition_id": str(schedule.definition_id),
                    "dataset_version_id": str(version.id),
                },
                idempotency_key,
                max_attempts=3,
            )
            schedule.last_enqueued_at = now
            enqueued += 1
        await self.db.flush()
        return enqueued

    async def enqueue_postgres_capture(self, user: User, workspace_id: UUID, source_id: UUID, request_id: UUID | None = None, expected_previous_job_id: str | None = None):
        """Queue a user-authorized capture; credentials never enter the job payload."""
        await self._workspace_writer(user, workspace_id)
        result = await self.db.execute(
            select(MetricSource).where(
                MetricSource.id == source_id,
                MetricSource.workspace_id == workspace_id,
                MetricSource.source_type == "postgresql",
            )
        )
        source = result.scalars().first()
        if source is None or source.connection_id is None:
            raise LookupError("PostgreSQL source not found")
        durable = source.capture_config.get("durable_small_store") is True
        if durable:
            await self._workspace_owner(user, workspace_id)
            source = await self.db.get(MetricSource, source_id, with_for_update=True, populate_existing=True)
            if request_id is None:
                raise ValueError("Small durable captures require a stable request ID.")
            idempotency_key=f"snapshot-capture:{source.id}:{request_id}"
            existing=(await self.db.execute(select(DurableJob).where(DurableJob.workspace_id==workspace_id,
                DurableJob.idempotency_key==idempotency_key))).scalars().first()
            if existing is not None:
                if existing.job_type!="SNAPSHOT_CAPTURE" or existing.input_payload!={"source_id":str(source.id),"durable_small_store":True}:
                    raise ValueError("Capture request identity conflicts with a retained job.")
                return existing
            if not get_settings().metrictrace_small_durable_capture_enabled:
                raise ValueError("Small durable capture is disabled by the operator.")
            # Compare-and-set is inside the per-source row lock, after the
            # exact request retry lookup. An observed empty history is distinct
            # from an omitted baseline. An old request can always be recovered.
            latest = await self._latest_durable_capture(workspace_id, source_id, source)
            expected = latest["job_id"] if latest else "none"
            if expected_previous_job_id != expected:
                raise durable_small.CaptureBaselineConflict("Capture history changed or was not confirmed. Recover current server capture before requesting new history.")
            if latest and latest["status"] not in {"SUCCEEDED", "FAILED", "CANCELLED"}:
                raise durable_small.CaptureBaselineConflict("Previous capture is not terminal. Recover its server status first.")
            if source.capture_status in {"queued", "capturing"}:
                raise ValueError("This source already has a capture in progress.")
        else:
            idempotency_key=f"snapshot-capture:{source.id}:{uuid.uuid4()}"
        connection = await ConnectionService(self.db).get_connection(source.connection_id, user.id)
        if connection is None or not connection.is_active:
            raise LookupError("The source connection is unavailable.")
        source.capture_status = "queued"
        job = await DurableJobQueue(self.db, get_settings().metrictrace_job_lease_seconds).enqueue(
            workspace_id,
            "SNAPSHOT_CAPTURE",
            {"source_id": str(source.id), **({"durable_small_store": True} if durable else {})},
            idempotency_key,
            max_attempts=1 if durable else 3,
        )
        if durable:
            # The source's compare-and-set pointer is published in the same
            # transaction as the job. Clock skew must not reorder accepted
            # requests when concurrent clients use different processes.
            source.capture_config = {**source.capture_config, "latest_durable_capture_job_id": str(job.id)}
        await self.db.flush()
        self._record_audit(
            user, workspace_id, "snapshot_capture.queued", "durable_job", job.id,
            {"source_id": str(source.id)},
        )
        return job

    async def execute_postgres_capture(
        self, workspace_id: UUID, source_id: UUID, *, job_id: UUID | None = None,
        queue: DurableJobQueue | None = None, worker_id: str = "", fencing_token: int = 0,
        expected_durable: bool = False,
    ) -> DatasetVersion:
        """Worker-only capture execution after API authorization and queue fencing.

        The source read happens after committing the short metadata state update,
        so a worker never holds a metadata transaction while reading PostgreSQL
        or uploading Parquet objects.
        """
        result = await self.db.execute(
            select(MetricSource, DBConnection)
            .join(DBConnection, MetricSource.connection_id == DBConnection.id)
            .where(
                MetricSource.id == source_id,
                MetricSource.workspace_id == workspace_id,
                MetricSource.source_type == "postgresql",
                DBConnection.is_active.is_(True),
            )
        )
        row = result.first()
        if row is None:
            raise LookupError("PostgreSQL source or active connection not found")
        source, connection = row
        configured_tables = [CaptureTable(**entry) for entry in source.capture_config.get("tables", [])]
        if not configured_tables:
            raise ValueError("The source has no selected tables.")
        durable = source.capture_config.get("durable_small_store") is True
        if durable != expected_durable:
            raise durable_small.DurableSnapshotError("Capture storage policy does not match the authorized job.")
        if durable:
            if not get_settings().metrictrace_small_durable_capture_enabled or job_id is None or queue is None:
                raise durable_small.DurableSnapshotError("Small durable capture is disabled or not job-bound.")
            authoritative = await queue._owned(job_id, worker_id, fencing_token)
            if authoritative.workspace_id != workspace_id or authoritative.job_type != "SNAPSHOT_CAPTURE" or authoritative.input_payload.get("source_id") != str(source_id) or authoritative.input_payload.get("durable_small_store") is not True:
                raise durable_small.DurableSnapshotError("Durable capture job binding is invalid.")
            if authoritative.attempt_count != 1:
                raise durable_small.DurableSnapshotError("Interrupted capture cannot recreate its historical source version. Start a new explicit capture.")
        connection_string = ConnectionService(self.db).build_connection_string(connection)
        source.capture_status = "capturing"
        await self.db.commit()

        settings = get_settings()
        limits = CaptureLimits(
            batch_rows=settings.metrictrace_capture_batch_rows,
            max_tables=settings.metrictrace_capture_max_tables,
            max_rows=settings.metrictrace_capture_max_rows,
            max_bytes=settings.metrictrace_capture_max_bytes,
            timeout_seconds=settings.metrictrace_capture_timeout_seconds,
        )
        prepared = None
        if durable:
            # Capture streams only to an isolated temporary local directory.
            # Source read completes before any quota lock or metadata publication.
            limits = CaptureLimits(batch_rows=min(limits.batch_rows,256),max_tables=min(limits.max_tables,durable_small.MAX_TABLES),
                max_rows=min(limits.max_rows,durable_small.MAX_ROWS),max_bytes=min(limits.max_bytes,durable_small.MAX_SNAPSHOT-durable_small.MAX_MANIFEST),
                timeout_seconds=limits.timeout_seconds)
            with tempfile.TemporaryDirectory(prefix="metrictrace-durable-stage-") as staging:
                store = LocalSnapshotStore(staging)
                snapshot = await PostgresSnapshotCapture(store,limits).capture(connection_string,workspace_id,source.id,configured_tables)
                prepared = durable_small.staged_snapshot(store,workspace_id,source.id,snapshot,configured_tables)
            # Recheck authoritative lease *after* source I/O. No publication on
            # an expired fence; queue.succeed will verify again before commit.
            await queue._owned(job_id,worker_id,fencing_token)
        else:
            try:
                snapshot = await PostgresSnapshotCapture(snapshot_store_from_settings(settings), limits).capture(
                    connection_string, workspace_id, source.id, configured_tables
                )
            except Exception:
                source.capture_status = "failed"
                await self.db.commit()
                raise

        parent_result = await self.db.execute(
            select(DatasetVersion.id)
            .where(DatasetVersion.source_id == source.id, DatasetVersion.status == "ready")
            .order_by(DatasetVersion.captured_at.desc())
            .limit(1)
        )
        version = DatasetVersion(
            source_id=source.id,
            parent_version_id=parent_result.scalar_one_or_none(),
            manifest_uri=snapshot.manifest_key,
            content_hash=snapshot.content_hash,
            row_count=snapshot.row_count,
            byte_size=snapshot.byte_size,
            schema_json=snapshot.schema,
            source_snapshot_at=snapshot.source_snapshot_at,
            temporal_summary={"source_snapshot": "postgresql_mvcc", "tables": [{"schema": item["schema"], "table": item["table"], "valid_time": item.get("valid_time")} for item in snapshot.schema["tables"]]},
            consistency_level="postgresql_repeatable_read",
            status="ready",
            **({"storage_backend":durable_small.BACKEND,"capture_job_id":job_id} if durable else {}),
        )
        source.capture_status = "ready"
        self.db.add(version)
        if durable:
            await self.db.flush()
            await durable_small.publish_objects(self.db,workspace_id,version,prepared)
            # The worker commits DatasetVersion, blob objects, both quota
            # reservations, source state and fenced successful job together.
            return version
        await self.db.commit()
        await self.db.refresh(version)
        return version

    async def latest_durable_capture_for_owner(self, user: User, workspace_id: UUID, source_id: UUID) -> dict[str, str] | None:
        """Read-only recovery of the newest server-accepted durable request."""
        await self._workspace_owner(user, workspace_id)
        source = await self.db.get(MetricSource, source_id)
        if (source is None or source.workspace_id != workspace_id or source.source_type != "postgresql"
                or source.capture_config.get("durable_small_store") is not True):
            raise LookupError("Durable PostgreSQL source not found")
        return await self._latest_durable_capture(workspace_id, source_id, source)

    async def _latest_durable_capture(self, workspace_id: UUID, source_id: UUID, source: MetricSource) -> dict[str, str] | None:
        """Caller has already authorized scope; enqueue additionally owns source lock."""
        prefix = f"snapshot-capture:{source_id}:"
        pointer = source.capture_config.get("latest_durable_capture_job_id")
        if pointer is not None:
            try:
                job = await self.db.get(DurableJob, UUID(pointer), populate_existing=True)
            except (TypeError, ValueError, AttributeError) as exc:
                raise ValueError("Latest durable capture identity could not be verified") from exc
            if job is None or job.workspace_id != workspace_id or job.job_type != "SNAPSHOT_CAPTURE" or not job.idempotency_key.startswith(prefix):
                raise ValueError("Latest durable capture identity could not be verified")
        else:
            # Existing R2 sources have no transactional pointer. Resolve
            # their newest historical job once; new admissions set pointer.
            job = (await self.db.execute(
                select(DurableJob).where(
                    DurableJob.workspace_id == workspace_id, DurableJob.job_type == "SNAPSHOT_CAPTURE",
                    DurableJob.idempotency_key.startswith(prefix),
                ).order_by(DurableJob.created_at.desc(), DurableJob.id.desc()).limit(1)
            )).scalar_one_or_none()
            if job is None:
                return None
        try:
            request_id = UUID(job.idempotency_key[len(prefix):])
            if (job.input_payload != {"source_id": str(source_id), "durable_small_store": True}
                    or job.status not in {"QUEUED", "RUNNING", "RETRY_WAIT", "SUCCEEDED", "FAILED", "CANCELLED"}):
                raise ValueError
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("Latest durable capture identity could not be verified") from exc
        return {"request_id": str(request_id), "job_id": str(job.id), "status": job.status}

    async def capture_job_for_user(
        self, user: User, workspace_id: UUID, source_id: UUID, job_id: UUID
    ):
        """Read a capture job only when its workspace and source both match."""
        await self._owned_workspace(user, workspace_id)
        job = await self.db.get(DurableJob, job_id)
        if (
            job is None
            or job.workspace_id != workspace_id
            or job.job_type != "SNAPSHOT_CAPTURE"
            or job.input_payload.get("source_id") != str(source_id)
        ):
            raise LookupError("Snapshot capture job not found")
        return job

    async def create_metric_pair(self, user: User, workspace_id: UUID, source_id: UUID, **inputs) -> dict:
        """Create two immutable definitions for one owned source; never execute SQL."""
        workspace = await self._workspace_owner(user, workspace_id)
        source = (await self.db.execute(
            select(MetricSource).where(MetricSource.id == source_id, MetricSource.workspace_id == workspace.id)
        )).scalars().first()
        if source is None:
            raise LookupError("Data source is unavailable in this workspace")
        if source.source_type == "postgresql":
            tables = [str(entry["table"]).lower() for entry in source.capture_config.get("tables", []) if isinstance(entry,dict) and entry.get("table")]
            if len(set(tables)) != len(tables):
                raise ValueError("Captured table names must be unique across schemas.")
            allowed_tables = set(tables)
        elif source.source_type in {"import", "fixture"}:
            allowed_tables = {"source_data"}
        else:
            raise ValueError("This source type does not support metric definition pairs.")
        validated = build_metric_pair(source_id=str(source.id), allowed_tables=allowed_tables, **inputs)
        existing = (await self.db.execute(select(Metric.id).where(
            Metric.workspace_id == workspace.id, Metric.name == validated["name"]
        ))).scalar_one_or_none()
        if existing is not None:
            raise MetricPairConflict("A metric with this name already exists. Choose a new name; definitions are immutable.")
        try:
            async with self.db.begin_nested():
                metric = Metric(workspace_id=workspace.id,name=validated["name"],description=encode_scope(validated["scope"]))
                self.db.add(metric)
                await self.db.flush()
                definitions = [
                    MetricDefinition(metric_id=metric.id,version=i+1,sql=statement["sql"],
                        normalized_sql_hash=statement["sha256"],unit=validated["unit"],currency=validated["currency"],
                        lifecycle_state="active" if i==0 else "candidate")
                    for i,statement in enumerate(validated["definitions"])
                ]
                self.db.add_all(definitions)
                await self.db.flush()
                self._record_audit(user,workspace.id,"metric_pair.created","metric",metric.id,
                    {"source_id":str(source.id),"definition_ids":[str(d.id) for d in definitions],"scope":validated["scope"]})
        except IntegrityError as exc:
            raise MetricPairConflict("Metric name already exists or registration conflicted; nothing was overwritten.") from exc
        return {"metric_id":str(metric.id),"source_id":str(source.id),
            "old_definition_id":str(definitions[0].id),"new_definition_id":str(definitions[1].id),
            "scope":validated["scope"],"status":"registered_not_executed"}

    async def replay_options_for_user(self, user: User, workspace_id: UUID) -> dict[str, list[dict[str, str]]]:
        """Return only workspace-owned immutable replay inputs for the UI."""
        await self._owned_workspace(user, workspace_id)
        versions = await self.db.execute(
            select(DatasetVersion, MetricSource)
            .join(MetricSource, DatasetVersion.source_id == MetricSource.id)
            .where(MetricSource.workspace_id == workspace_id, DatasetVersion.status == "ready")
            .order_by(DatasetVersion.captured_at.desc())
        )
        definitions = await self.db.execute(
            select(MetricDefinition, Metric)
            .join(Metric, MetricDefinition.metric_id == Metric.id)
            .where(Metric.workspace_id == workspace_id)
            .order_by(Metric.name, MetricDefinition.version)
        )
        return {
            "dataset_versions": [
                {"id": str(version.id), "source_id": str(source.id), "source_name": source.name,
                 "connection_id": str(source.connection_id) if source.connection_id else None,
                 "captured_at": version.captured_at.isoformat(), "content_hash": version.content_hash}
                for version, source in versions
            ],
            "metric_definitions": [
                {"id": str(definition.id), "metric_id": str(metric.id), "metric_name": metric.name,
                 "version": str(definition.version), "sql_hash": definition.normalized_sql_hash,
                 **({"source_id": scope["source_id"]} if (scope := decode_scope(metric.description)) else {})}
                for definition, metric in definitions
            ],
        }

    async def replay_workspace_for_user(self, user: User) -> dict[str, Any]:
        """Return the caller's default workspace and its authorized replay inputs.

        The web client must never infer a workspace identifier from local state.
        Creating an empty default workspace is the same behavior used by the
        existing MetricTrace entry points and does not create fixture data.
        """
        workspace = await self.workspace_for_user(user)
        return {
            "workspace_id": str(workspace.id),
            "options": await self.replay_options_for_user(user, workspace.id),
        }

    async def observations_for_user(
        self, user: User, workspace_id: UUID, definition_id: UUID, limit: int = 100
    ) -> list[dict[str, Any]]:
        """Read bounded actual execution observations for one owned definition."""
        workspace = await self._owned_workspace(user, workspace_id)
        definition = (
            await self.db.execute(
                select(MetricDefinition)
                .join(Metric)
                .where(MetricDefinition.id == definition_id, Metric.workspace_id == workspace.id)
            )
        ).scalars().first()
        if definition is None:
            raise LookupError("Metric definition is unavailable in this workspace")
        observations = list(
            (
                await self.db.execute(
                    select(MetricObservation)
                    .where(MetricObservation.definition_id == definition.id)
                    .order_by(MetricObservation.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )
        return [
            {
                "id": str(item.id),
                "definition_id": str(item.definition_id),
                "dataset_version_id": str(item.dataset_version_id),
                "schedule_id": str(item.schedule_id) if item.schedule_id else None,
                "result": item.result_text,
                "status": item.status,
                "warnings": item.warnings,
                "duration_ms": item.duration_ms,
                "created_at": item.created_at.isoformat(),
            }
            for item in observations
        ]

    async def queue_health_for_user(self, user: User, workspace_id: UUID) -> dict[str, Any]:
        """Return bounded queue and component liveness metadata without identities."""
        await self._owned_workspace(user, workspace_id)
        rows = list(
            (
                await self.db.execute(
                    select(DurableJob.status, func.count(DurableJob.id))
                    .where(DurableJob.workspace_id == workspace_id)
                    .group_by(DurableJob.status)
                )
            ).all()
        )
        counts = {str(status): int(count) for status, count in rows}
        oldest_queued = (
            await self.db.execute(
                select(func.min(DurableJob.created_at)).where(
                    DurableJob.workspace_id == workspace_id,
                    DurableJob.status.in_(("QUEUED", "RETRY_WAIT")),
                )
            )
        ).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        settings = get_settings()
        windows = {
            "worker": max(15, int(settings.metrictrace_worker_idle_seconds * 3)),
            "scheduler": max(60, settings.metrictrace_scheduler_poll_seconds * 3),
        }
        heartbeat_rows = list(
            (
                await self.db.execute(
                    select(RuntimeHeartbeat.component, func.max(RuntimeHeartbeat.updated_at))
                    .where(RuntimeHeartbeat.component.in_(tuple(windows)))
                    .group_by(RuntimeHeartbeat.component)
                )
            ).all()
        )
        latest = {str(component): timestamp for component, timestamp in heartbeat_rows}
        components = []
        for component, window_seconds in windows.items():
            seen_at = latest.get(component)
            if seen_at is not None and seen_at.tzinfo is None:
                seen_at = seen_at.replace(tzinfo=timezone.utc)
            components.append(
                {
                    "component": component,
                    "status": "healthy" if seen_at and (now - seen_at).total_seconds() <= window_seconds else ("stale" if seen_at else "not_observed"),
                    "last_heartbeat_at": seen_at.isoformat() if seen_at else None,
                }
            )
        return {
            "queue": {
                "status_counts": dict(sorted(counts.items())),
                "pending_count": counts.get("QUEUED", 0) + counts.get("RETRY_WAIT", 0),
                "running_count": counts.get("RUNNING", 0),
                "failed_count": counts.get("FAILED", 0),
                "oldest_pending_at": oldest_queued.isoformat() if oldest_queued else None,
            },
            "components": components,
            "limitations": [
                "Component status is an aggregate heartbeat signal, not an execution or delivery guarantee.",
                "Job payloads, worker identities, credentials, and error details are intentionally excluded.",
            ],
        }

    async def record_runtime_heartbeat(self, component: str, instance_id: str) -> None:
        """Upsert an internal component heartbeat; callers commit with their normal loop cycle."""
        if component not in {"worker", "scheduler"}:
            raise ValueError("Unknown runtime component")
        instance_key = hashlib.sha256(instance_id.encode("utf-8")).hexdigest()
        row = (
            await self.db.execute(
                select(RuntimeHeartbeat).where(
                    RuntimeHeartbeat.component == component,
                    RuntimeHeartbeat.instance_key == instance_key,
                )
            )
        ).scalars().first()
        if row is None:
            self.db.add(RuntimeHeartbeat(component=component, instance_key=instance_key))
        else:
            row.updated_at = datetime.now(timezone.utc)
        await self.db.flush()

    @staticmethod
    def _sql_hash(sql: str) -> str:
        return hashlib.sha256(" ".join(sql.split()).encode("utf-8")).hexdigest()

    async def _execute_cell(
        self,
        definition: MetricDefinition,
        version: DatasetVersion,
        workspace_id: UUID,
        source_type: str,
    ) -> tuple[str, int]:
        """Execute one replay cell only against its immutable captured inputs.

        PostgreSQL captures live in the tenant-scoped snapshot store (including
        S3/MinIO); imported fixtures retain their pre-existing local-Parquet
        compatibility path.  Keeping the distinction explicit prevents a
        missing remote snapshot from silently reading an unrelated local file.
        """
        started = time.perf_counter()
        if source_type == "postgresql":
            store = await self._store_for_version(workspace_id, version)
            with tempfile.TemporaryDirectory(prefix="metrictrace-replay-") as raw_temp:
                temp_dir = Path(raw_temp)
                try:
                    datasets, _ = self._materialize_join_objects(store, workspace_id, version, temp_dir)
                except JoinAuditError as exc:
                    raise ValueError("Replay snapshot is unavailable or invalid.") from exc
                result = execute_local_scalar_in_process(
                    datasets,
                    definition.sql,
                    LocalReplayLimits(),
                    allowed_roots=(str(temp_dir),),
                )
        else:
            # Legacy imports and the demo fixture predate SnapshotStore.  They
            # remain single-table `source_data` inputs until migrated.
            parquet_path = self.storage.parquet_path(version.manifest_uri)
            result = execute_local_scalar_in_process(
                str(parquet_path),
                definition.sql,
                LocalReplayLimits(),
                allowed_roots=(str(self.storage.root),),
            )
        return str(result), round((time.perf_counter() - started) * 1000)

    async def execute_scheduled_observation(
        self,
        durable_job_id: UUID,
        schedule_id: UUID,
        definition_id: UUID,
        dataset_version_id: UUID,
        queue: DurableJobQueue,
        worker_id: str,
        fencing_token: int,
    ) -> dict[str, Any]:
        """Execute one schedule job with the same fencing as replay cells."""
        schedule = await self.db.get(MetricObservationSchedule, schedule_id)
        definition = await self.db.get(MetricDefinition, definition_id)
        version = await self.db.get(DatasetVersion, dataset_version_id)
        source = await self.db.get(MetricSource, version.source_id) if version else None
        if (
            schedule is None
            or definition is None
            or version is None
            or source is None
            or not schedule.is_active
            or schedule.definition_id != definition.id
            or schedule.source_id != source.id
            or schedule.workspace_id != source.workspace_id
        ):
            # Deactivation intentionally completes an already-claimed job
            # without producing an observation or retrying it.
            if schedule is not None and not schedule.is_active:
                return {"schedule_id": str(schedule.id), "status": "deactivated"}
            raise LookupError("Scheduled observation inputs are unavailable")
        await self.db.commit()
        try:
            result, duration = await self._execute_cell(
                definition, version, schedule.workspace_id, source.source_type
            )
            await queue._owned(durable_job_id, worker_id, fencing_token)
            observation = (
                await self.db.execute(
                    select(MetricObservation)
                    .where(MetricObservation.durable_job_id == durable_job_id)
                    .with_for_update()
                )
            ).scalars().first()
            if observation is None:
                observation = MetricObservation(
                    definition_id=definition.id,
                    dataset_version_id=version.id,
                    schedule_id=schedule.id,
                    durable_job_id=durable_job_id,
                    result_text=result,
                    status="completed",
                    duration_ms=duration,
                )
                self.db.add(observation)
            else:
                observation.result_text = result
                observation.status = "completed"
                observation.warnings = []
                observation.duration_ms = duration
            await self.db.flush()
            return {"observation_id": str(observation.id), "status": observation.status, "duration_ms": duration}
        except Exception:
            await queue._owned(durable_job_id, worker_id, fencing_token)
            observation = (
                await self.db.execute(
                    select(MetricObservation)
                    .where(MetricObservation.durable_job_id == durable_job_id)
                    .with_for_update()
                )
            ).scalars().first()
            if observation is None:
                observation = MetricObservation(
                    definition_id=definition_id,
                    dataset_version_id=dataset_version_id,
                    schedule_id=schedule_id,
                    durable_job_id=durable_job_id,
                    status="failed",
                    warnings=[{"code": "execution_failed", "message": "Historical metric execution failed."}],
                )
                self.db.add(observation)
            else:
                observation.status = "failed"
                observation.warnings = [{"code": "execution_failed", "message": "Historical metric execution failed."}]
            await self.db.flush()
            raise

    async def replay(
        self,
        user: User,
        workspace_id: UUID,
        old_version_id: UUID,
        new_version_id: UUID,
        old_definition_id: UUID,
        new_definition_id: UUID,
    ) -> ReplayJob:
        workspace = await self._workspace_writer(user, workspace_id)
        versions = await self.db.execute(
            select(DatasetVersion, MetricSource)
            .join(MetricSource, DatasetVersion.source_id == MetricSource.id)
            .where(DatasetVersion.id.in_([old_version_id, new_version_id]), MetricSource.workspace_id == workspace.id)
        )
        owned_versions = {version.id: (version, source) for version, source in versions.all()}
        if set(owned_versions) != {old_version_id, new_version_id}:
            raise LookupError("One or more dataset versions are unavailable in this workspace")
        definitions = await self.db.execute(
            select(MetricDefinition)
            .join(Metric)
            .where(MetricDefinition.id.in_([old_definition_id, new_definition_id]), Metric.workspace_id == workspace.id)
        )
        owned_definitions = {definition.id: definition for definition in definitions.scalars().all()}
        if set(owned_definitions) != {old_definition_id, new_definition_id}:
            raise LookupError("One or more metric definitions are unavailable in this workspace")

        job = ReplayJob(workspace_id=workspace.id, status="running")
        self.db.add(job)
        await self.db.flush()
        inputs = (
            ("old_data_old_definition", old_definition_id, old_version_id),
            ("old_data_new_definition", new_definition_id, old_version_id),
            ("new_data_old_definition", old_definition_id, new_version_id),
            ("new_data_new_definition", new_definition_id, new_version_id),
        )
        results: dict[str, Decimal] = {}
        for label, definition_id, version_id in inputs:
            definition = owned_definitions[definition_id]
            version, source = owned_versions[version_id]
            cell = ReplayCell(
                replay_job_id=job.id,
                label=label,
                definition_id=definition_id,
                dataset_version_id=version_id,
                status="running",
            )
            self.db.add(cell)
            await self.db.flush()
            try:
                result, duration = await self._execute_cell(definition, version, workspace.id, source.source_type)
                cell.result_text, cell.duration_ms, cell.status = result, duration, "completed"
                results[label] = Decimal(result)
                self.db.add(
                    MetricObservation(
                        definition_id=definition_id,
                        dataset_version_id=version_id,
                        result_text=result,
                        status="completed",
                        duration_ms=duration,
                    )
                )
            except Exception:
                cell.status, cell.error = "failed", "Replay cell execution failed."
                job.status = "failed"
        if job.status != "failed":
            old_old = results["old_data_old_definition"]
            old_new = results["old_data_new_definition"]
            new_old = results["new_data_old_definition"]
            new_new = results["new_data_new_definition"]
            job.attribution = four_way_attribution(old_old, old_new, new_old, new_new)
            job.status = "completed"
        job.completed_at = datetime.now(timezone.utc)
        await self.db.flush()
        return job

    async def submit_replay(self, user: User, workspace_id: UUID, old_version_id: UUID, new_version_id: UUID, old_definition_id: UUID, new_definition_id: UUID) -> ReplayJob:
        """Persist four immutable replay cells and enqueue independent workers."""
        workspace = await self._workspace_writer(user, workspace_id)
        if old_version_id == new_version_id or old_definition_id == new_definition_id:
            raise ValueError("Replay requires two distinct snapshot versions and two distinct definitions.")
        versions = await self.db.execute(select(DatasetVersion, MetricSource).join(MetricSource, DatasetVersion.source_id == MetricSource.id).where(DatasetVersion.id.in_([old_version_id, new_version_id]), MetricSource.workspace_id == workspace.id, DatasetVersion.status == "ready"))
        owned_versions = {version.id: version for version, _ in versions.all()}
        definitions = await self.db.execute(select(MetricDefinition, Metric).join(Metric, MetricDefinition.metric_id == Metric.id).where(MetricDefinition.id.in_([old_definition_id, new_definition_id]), Metric.workspace_id == workspace.id))
        definition_rows = definitions.all()
        owned_definitions = {definition.id: definition for definition, _ in definition_rows}
        metrics = {metric.id: metric for _, metric in definition_rows}
        if set(owned_versions) != {old_version_id, new_version_id} or set(owned_definitions) != {old_definition_id, new_definition_id}:
            raise LookupError("Replay inputs are unavailable in this workspace")
        if owned_versions[old_version_id].source_id != owned_versions[new_version_id].source_id:
            raise ValueError("Replay dataset versions must belong to the same data source")
        if owned_definitions[old_definition_id].metric_id != owned_definitions[new_definition_id].metric_id:
            raise ValueError("Replay definitions must belong to the same metric")
        old_definition, new_definition = owned_definitions[old_definition_id], owned_definitions[new_definition_id]
        if old_definition.unit != new_definition.unit or old_definition.currency != new_definition.currency:
            raise ValueError("Replay definitions must use the same declared unit and currency.")
        scope = decode_scope(metrics[old_definition.metric_id].description)
        if scope and scope["source_id"] != str(owned_versions[old_version_id].source_id):
            raise ValueError("This metric pair is bound to a different data source.")
        if scope:
            if (old_definition.normalized_sql_hash != scope["original_sql_sha256"]
                or new_definition.normalized_sql_hash != scope["revised_sql_sha256"]):
                raise ValueError("Select the registered original and revised definitions in order.")
            if owned_versions[old_version_id].captured_at >= owned_versions[new_version_id].captured_at:
                raise ValueError("The original capture must precede the corrected capture.")
            previous_observed = owned_versions[old_version_id].source_snapshot_at
            revised_observed = owned_versions[new_version_id].source_snapshot_at
            if previous_observed is not None and revised_observed is not None and previous_observed > revised_observed:
                raise ValueError("Source observation chronology contradicts the capture order.")
        replay = ReplayJob(workspace_id=workspace.id, status="queued")
        self.db.add(replay)
        await self.db.flush()
        queue = DurableJobQueue(self.db, get_settings().metrictrace_job_lease_seconds)
        for label, definition_id, version_id in (("old_data_old_definition", old_definition_id, old_version_id), ("old_data_new_definition", new_definition_id, old_version_id), ("new_data_old_definition", old_definition_id, new_version_id), ("new_data_new_definition", new_definition_id, new_version_id)):
            definition, version = owned_definitions[definition_id], owned_versions[version_id]
            fingerprint = hashlib.sha256(f"{workspace.id}:{version.content_hash}:{definition.normalized_sql_hash}:v1".encode()).hexdigest()
            cell = ReplayCell(replay_job_id=replay.id, label=label, definition_id=definition_id, dataset_version_id=version_id, status="queued", execution_fingerprint=fingerprint)
            self.db.add(cell)
            await self.db.flush()
            durable = await queue.enqueue(workspace.id, "REPLAY_CELL_EXECUTION", {"cell_id": str(cell.id)}, f"replay-cell:{cell.id}")
            cell.durable_job_id = durable.id
        await self.db.flush()
        self._record_audit(
            user, workspace.id, "replay.queued", "replay_job", replay.id,
            {"old_version_id": str(old_version_id), "new_version_id": str(new_version_id), "old_definition_id": str(old_definition_id), "new_definition_id": str(new_definition_id)},
        )
        return replay

    async def cancel_replay(self, user: User, replay_id: UUID) -> ReplayJob:
        """Cancel a replay and fence every cell from publishing further results."""
        replay = await self.db.get(ReplayJob, replay_id, with_for_update=True)
        if replay is None:
            raise LookupError("Replay not found")
        await self._workspace_writer(user, replay.workspace_id)
        if replay.status in {"completed", "failed", "cancelled"}:
            return replay

        cells = list(
            (
                await self.db.execute(
                    select(ReplayCell).where(ReplayCell.replay_job_id == replay.id).with_for_update()
                )
            ).scalars()
        )
        queue = DurableJobQueue(self.db, get_settings().metrictrace_job_lease_seconds)
        for cell in cells:
            if cell.durable_job_id:
                durable = await self.db.get(DurableJob, cell.durable_job_id, with_for_update=True)
                if durable is not None:
                    await queue.cancel(durable)
            if cell.status not in {"completed", "failed", "cancelled"}:
                cell.status, cell.error = "cancelled", "Cancelled by an authorized user."
        replay.status, replay.completed_at = "cancelled", datetime.now(timezone.utc)
        await self.db.flush()
        self._record_audit(user, replay.workspace_id, "replay.cancelled", "replay_job", replay.id)
        return replay

    async def execute_queued_cell(self, cell_id: UUID, queue: DurableJobQueue, worker_id: str, fencing_token: int) -> dict:
        # Read and mark the cell in a short metadata transaction. Computation
        # happens only after the commit below, so a slow DuckDB query never
        # holds a row lock or metadata transaction.
        cell = await self.db.get(ReplayCell, cell_id)
        if not cell or not cell.durable_job_id:
            raise LookupError("Replay cell not found")
        if cell.status == "completed":
            return {"cell_id": str(cell.id), "status": cell.status}
        cell.status = "running"
        definition = await self.db.get(MetricDefinition, cell.definition_id)
        version = await self.db.get(DatasetVersion, cell.dataset_version_id)
        replay = await self.db.get(ReplayJob, cell.replay_job_id)
        source = await self.db.get(MetricSource, version.source_id) if version else None
        if definition is None or version is None or replay is None or source is None or source.workspace_id != replay.workspace_id:
            raise LookupError("Replay cell inputs are unavailable")
        await self.db.commit()
        try:
            result, duration = await self._execute_cell(definition, version, replay.workspace_id, source.source_type)
            await queue._owned(cell.durable_job_id, worker_id, fencing_token)
            cell = await self.db.get(ReplayCell, cell_id, with_for_update=True)
            if cell is None or cell.status == "completed":
                return {"cell_id": str(cell_id), "status": "completed"}
            cell.result_text, cell.duration_ms, cell.status, cell.error = result, duration, "completed", None
            self.db.add(MetricObservation(definition_id=cell.definition_id, dataset_version_id=cell.dataset_version_id, result_text=result, status="completed", duration_ms=duration))
        except Exception:
            await queue._owned(cell.durable_job_id, worker_id, fencing_token)
            failed = await self.db.get(ReplayCell, cell_id, with_for_update=True)
            if failed is not None:
                failed.status, failed.error = "failed", "Replay cell execution failed."
            raise
        await self._finalize_replay(cell.replay_job_id)
        return {"cell_id": str(cell.id), "status": cell.status, "duration_ms": cell.duration_ms}

    async def _finalize_replay(self, replay_id: UUID) -> None:
        replay = await self.db.get(ReplayJob, replay_id, with_for_update=True)
        cells = list((await self.db.execute(select(ReplayCell).where(ReplayCell.replay_job_id == replay_id))).scalars())
        if any(cell.status == "failed" for cell in cells):
            replay.status = "failed"
            replay.completed_at = datetime.now(timezone.utc)
        elif len(cells) == 4 and all(cell.status == "completed" for cell in cells):
            values = {cell.label: Decimal(cell.result_text) for cell in cells}
            replay.attribution = four_way_attribution(values["old_data_old_definition"], values["old_data_new_definition"], values["new_data_old_definition"], values["new_data_new_definition"])
            replay.status, replay.completed_at = "completed", datetime.now(timezone.utc)
        elif any(cell.status == "running" for cell in cells):
            replay.status = "running"

    async def demo(self, user: User) -> dict[str, Any]:
        """Create and replay the canonical no-AI metric-regression fixture once."""
        workspace = await self.workspace_for_user(user, owned_demo=True)
        source_result = await self.db.execute(
            select(MetricSource).where(MetricSource.workspace_id == workspace.id, MetricSource.name == "Monday revenue fixture", MetricSource.source_type == "fixture").order_by(MetricSource.created_at, MetricSource.id).limit(1)
        )
        source = source_result.scalars().first()
        if source is None:
            source = MetricSource(workspace_id=workspace.id, name="Monday revenue fixture", source_type="fixture")
            self.db.add(source)
            await self.db.flush()
            old_records = [
                {"order_id": "a-1", "amount_inr": 2_100_000, "status": "paid", "channel": "direct"},
                {"order_id": "a-2", "amount_inr": 300_000, "status": "paid", "channel": "marketplace"},
            ]
            new_records = [
                {"order_id": "a-1", "amount_inr": 1_800_000, "status": "paid", "channel": "direct"},
                {"order_id": "a-2", "amount_inr": 420_000, "status": "paid", "channel": "marketplace"},
            ]
            old_version = await self.capture_records(workspace, source, old_records)
            new_version = await self.capture_records(workspace, source, new_records, old_version.id)
            metric = Metric(workspace_id=workspace.id, name="Monday revenue", description="Paid order revenue in INR")
            self.db.add(metric)
            await self.db.flush()
            original_sql = "SELECT SUM(amount_inr) FROM source_data WHERE status = 'paid'"
            proposed_sql = "SELECT SUM(amount_inr) FROM source_data WHERE status = 'paid' AND channel <> 'marketplace'"
            old_definition = MetricDefinition(metric_id=metric.id, version=1, sql=original_sql, normalized_sql_hash=self._sql_hash(original_sql), unit="INR", currency="INR")
            new_definition = MetricDefinition(metric_id=metric.id, version=2, sql=proposed_sql, normalized_sql_hash=self._sql_hash(proposed_sql), unit="INR", currency="INR", lifecycle_state="candidate")
            self.db.add_all([old_definition, new_definition])
            await self.db.flush()
        else:
            versions = await self.db.execute(select(DatasetVersion).where(DatasetVersion.source_id == source.id).order_by(DatasetVersion.captured_at))
            ordered_versions = list(versions.scalars().all())
            metric_result = await self.db.execute(select(Metric).where(Metric.workspace_id == workspace.id, Metric.name == "Monday revenue"))
            metric = metric_result.scalars().one()
            definitions = await self.db.execute(select(MetricDefinition).where(MetricDefinition.metric_id == metric.id).order_by(MetricDefinition.version))
            ordered_definitions = list(definitions.scalars().all())
            old_version, new_version = ordered_versions[0], ordered_versions[-1]
            old_definition, new_definition = ordered_definitions[0], ordered_definitions[-1]

        job = await self.replay(user, workspace.id, old_version.id, new_version.id, old_definition.id, new_definition.id)
        cells = await self.db.execute(select(ReplayCell).where(ReplayCell.replay_job_id == job.id).order_by(ReplayCell.label))
        return {
            "workspace_id": str(workspace.id),
            "replay_id": str(job.id),
            "status": job.status,
            "headline": "Four exact executions reconstruct the ₹24 lakh to ₹18 lakh metric regression.",
            "inputs": {
                "old_dataset_version": str(old_version.id), "new_dataset_version": str(new_version.id),
                "old_definition": str(old_definition.id), "new_definition": str(new_definition.id),
            },
            "cells": [
                {"label": cell.label, "result_inr": cell.result_text, "status": cell.status, "error": cell.error}
                for cell in cells.scalars().all()
            ],
            "attribution": job.attribution,
        }
