"""Dormant transactional service. Do not attach to routes or call from production until consumer binding is enforced."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.authored_definition import AuthoredMetricDefinition
from app.models.metrictrace import DatasetVersion, Metric, MetricDefinition, MetricSource, Workspace, WorkspaceMember
from app.services.authored_definition_template import Scope, Template, digest, render_template


@dataclass(frozen=True)
class AuthorCommand:
    workspace_id: uuid.UUID
    source_id: uuid.UUID
    reference_version_id: uuid.UUID
    request_id: uuid.UUID
    metric_name: str
    expected_version: int
    scope: Scope
    template: Template
    unit: str
    currency: str | None
    attest_existing_baseline: bool = False


class AuthorConflict(ValueError):
    pass


class AuthoredDefinitionService:
    """Owner-only append, no query/provider/storage access. Caller owns transaction."""

    def __init__(self, session: AsyncSession):
        self.db = session

    async def author(self, actor_id: uuid.UUID, command: AuthorCommand) -> MetricDefinition:
        # Do not silently substitute SQLite's ignored FOR UPDATE semantics.
        if self.db.get_bind().dialect.name != "postgresql":
            raise RuntimeError("Metric definition authoring foundation requires PostgreSQL")
        if not isinstance(command.metric_name, str) or not command.metric_name.strip() or command.metric_name != command.metric_name.strip() or len(command.metric_name) > 255:
            raise ValueError("Provide a bounded metric name")
        if type(command.expected_version) is not int or command.expected_version < 0:
            raise ValueError("Expected version must be explicit and non-negative")
        request = asdict(command)
        for key in ("workspace_id", "source_id", "reference_version_id", "request_id"):
            request[key] = str(request[key])
        request_hash = digest(request)
        # One workspace lock serializes creation, append and idempotency lookups.
        workspace = (await self.db.execute(select(Workspace).join(WorkspaceMember)
            .where(Workspace.id == command.workspace_id, WorkspaceMember.user_id == actor_id,
                   WorkspaceMember.role == "owner").with_for_update(of=Workspace))).scalars().first()
        if workspace is None:
            raise LookupError("Workspace owner access is required")
        existing = (await self.db.execute(select(AuthoredMetricDefinition).where(
            AuthoredMetricDefinition.workspace_id == workspace.id,
            AuthoredMetricDefinition.request_id == command.request_id))).scalars().first()
        if existing is not None:
            if existing.actor_user_id != actor_id or existing.request_hash != request_hash:
                raise AuthorConflict("Request identifier already used with different inputs")
            definition = await self.db.get(MetricDefinition, existing.definition_id)
            if definition is None:
                raise AuthorConflict("Recorded definition unavailable")
            return definition

        version = (await self.db.execute(select(DatasetVersion).join(MetricSource)
            .where(DatasetVersion.id == command.reference_version_id, DatasetVersion.status == "ready",
                   MetricSource.id == command.source_id, MetricSource.workspace_id == workspace.id,
                   MetricSource.source_type == "postgresql"))).scalars().first()
        if version is None:
            raise LookupError("Reference capture is unavailable in this workspace")
        if not isinstance(version.content_hash, str) or len(version.content_hash) != 64:
            raise ValueError("Reference capture identity is incomplete")
        sql = render_template(command.scope, command.template, version.schema_json, command.unit, command.currency)
        scope, template = asdict(command.scope), asdict(command.template)
        metric = (await self.db.execute(select(Metric).where(
            Metric.workspace_id == workspace.id, Metric.name == command.metric_name))).scalars().first()
        if metric is None:
            if command.expected_version != 0 or not command.attest_existing_baseline:
                raise AuthorConflict("Explicitly attest the existing baseline before recording version one")
            metric = Metric(workspace_id=workspace.id, name=command.metric_name)
            self.db.add(metric)
            await self.db.flush()
            latest = None
        else:
            latest = (await self.db.execute(select(MetricDefinition).where(
                MetricDefinition.metric_id == metric.id).order_by(MetricDefinition.version.desc()).limit(1))).scalars().first()
            if latest is None or command.expected_version != latest.version or command.attest_existing_baseline:
                raise AuthorConflict("Metric version changed or baseline already exists")
            previous = await self.db.get(AuthoredMetricDefinition, latest.id)
            if previous is None:
                raise AuthorConflict("Legacy definitions cannot be mixed with authored definitions")
            if (previous.workspace_id != workspace.id or previous.source_id != command.source_id
                or previous.reference_version_id != version.id or previous.reference_content_hash != version.content_hash
                or previous.scope != scope or latest.unit != command.unit or latest.currency != command.currency):
                raise AuthorConflict("Authored versions must retain reference scope and unit")
        definition = MetricDefinition(metric_id=metric.id, version=(latest.version + 1 if latest else 1),
            sql=sql, normalized_sql_hash=hashlib.sha256(" ".join(sql.split()).encode()).hexdigest(),
            unit=command.unit, currency=command.currency, lifecycle_state="active" if latest is None else "candidate")
        self.db.add(definition)
        await self.db.flush()
        self.db.add(AuthoredMetricDefinition(definition_id=definition.id, workspace_id=workspace.id,
            source_id=command.source_id, reference_version_id=version.id, reference_content_hash=version.content_hash,
            actor_user_id=actor_id, request_id=command.request_id, request_hash=request_hash,
            template_hash=digest(template), scope=scope, template=template))
        await self.db.flush()
        return definition
