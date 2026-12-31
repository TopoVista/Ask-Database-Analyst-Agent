"""Dormant owner-only authoring. Never expose until all consumers enforce source binding."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import re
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


def _request_digest(actor_id: uuid.UUID, command: AuthorCommand, reference_hash: str) -> str:
    request = asdict(command)
    for key in ("workspace_id", "source_id", "reference_version_id", "request_id"):
        request[key] = str(request[key])
    return digest({"actor_user_id": str(actor_id), "command": request, "reference_content_hash": reference_hash})


def _valid_sha256(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _legacy_sql_hash(sql: str) -> str:
    # Preserve the existing replay hash contract; this is not semantic equality.
    return hashlib.sha256(" ".join(sql.split()).encode()).hexdigest()


def _verify_origin(
    origin: AuthoredMetricDefinition,
    definition: MetricDefinition,
    metric: Metric,
    version: DatasetVersion,
    actor_id: uuid.UUID,
    command: AuthorCommand,
    sql: str,
) -> None:
    """Check exact persisted identity against the caller and retained capture metadata."""
    if (
        origin.definition_id != definition.id
        or definition.metric_id != metric.id
        or metric.workspace_id != command.workspace_id
        or metric.name != command.metric_name
        or origin.workspace_id != command.workspace_id
        or origin.actor_user_id != actor_id
        or origin.request_id != command.request_id
        or origin.source_id != command.source_id
        or origin.reference_version_id != command.reference_version_id
        or version.id != command.reference_version_id
        or version.source_id != command.source_id
        or not _valid_sha256(version.content_hash)
        or origin.reference_content_hash != version.content_hash
        or origin.scope != asdict(command.scope)
        or origin.template != asdict(command.template)
        or not _valid_sha256(origin.request_hash)
        or origin.request_hash != _request_digest(actor_id, command, version.content_hash)
        or not _valid_sha256(origin.template_hash)
        or origin.template_hash != digest(asdict(command.template))
        or definition.version != command.expected_version + 1
        or definition.unit != command.unit
        or definition.currency != command.currency
        or definition.sql != sql
        or definition.normalized_sql_hash != _legacy_sql_hash(sql)
    ):
        raise AuthorConflict("Recorded authored definition or capture binding conflicts")


class AuthoredDefinitionService:
    """Owner-only append, no query/provider/storage access. Caller owns transaction."""

    def __init__(self, session: AsyncSession):
        self.db = session

    async def _lock_owner(self, actor_id: uuid.UUID, workspace_id: uuid.UUID) -> Workspace:
        # Serialize within the workspace, then re-check/lock current membership.
        workspace = (await self.db.execute(select(Workspace).join(WorkspaceMember)
            .where(Workspace.id == workspace_id, WorkspaceMember.user_id == actor_id,
                   WorkspaceMember.role == "owner").with_for_update(of=Workspace))).scalars().first()
        if workspace is None:
            raise LookupError("Workspace owner access is required")
        member = (await self.db.execute(select(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == actor_id)
            .with_for_update().execution_options(populate_existing=True))).scalars().first()
        if member is None or member.role != "owner":
            raise LookupError("Workspace owner access is required")
        return workspace

    async def _reference(self, command: AuthorCommand) -> DatasetVersion:
        version = (await self.db.execute(select(DatasetVersion).join(MetricSource)
            .where(DatasetVersion.id == command.reference_version_id, DatasetVersion.status == "ready",
                   MetricSource.id == command.source_id, MetricSource.workspace_id == command.workspace_id,
                   MetricSource.source_type == "postgresql").execution_options(populate_existing=True))).scalars().first()
        if version is None:
            raise LookupError("Reference capture is unavailable in this workspace")
        if not _valid_sha256(version.content_hash):
            raise ValueError("Reference capture identity is incomplete")
        return version

    async def author(self, actor_id: uuid.UUID, command: AuthorCommand) -> MetricDefinition:
        if self.db.get_bind().dialect.name != "postgresql":
            raise RuntimeError("Metric definition authoring foundation requires PostgreSQL")
        if not isinstance(command.metric_name, str) or not command.metric_name.strip() or command.metric_name != command.metric_name.strip() or len(command.metric_name) > 255:
            raise ValueError("Provide a bounded metric name")
        if type(command.expected_version) is not int or command.expected_version < 0:
            raise ValueError("Expected version must be explicit and non-negative")
        workspace = await self._lock_owner(actor_id, command.workspace_id)
        existing = (await self.db.execute(select(AuthoredMetricDefinition).where(
            AuthoredMetricDefinition.workspace_id == workspace.id,
            AuthoredMetricDefinition.request_id == command.request_id).execution_options(populate_existing=True))).scalars().first()
        if existing is not None and existing.actor_user_id != actor_id:
            raise AuthorConflict("Request identifier already used with different inputs")

        version = await self._reference(command)
        request_hash = _request_digest(actor_id, command, version.content_hash)
        if existing is not None and existing.request_hash != request_hash:
            raise AuthorConflict("Request identifier already used with different inputs or capture identity")
        sql = render_template(command.scope, command.template, version.schema_json, command.unit, command.currency)
        scope, template = asdict(command.scope), asdict(command.template)
        if existing is not None:
            pair = (await self.db.execute(select(MetricDefinition, Metric).join(Metric)
                .where(MetricDefinition.id == existing.definition_id, Metric.workspace_id == workspace.id)
                .execution_options(populate_existing=True))).first()
            if pair is None:
                raise AuthorConflict("Recorded definition unavailable")
            definition, metric = pair
            _verify_origin(existing, definition, metric, version, actor_id, command, sql)
            return definition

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
                MetricDefinition.metric_id == metric.id).order_by(MetricDefinition.version.desc()).limit(1)
                .execution_options(populate_existing=True))).scalars().first()
            if latest is None or command.expected_version != latest.version or command.attest_existing_baseline:
                raise AuthorConflict("Metric version changed or baseline already exists")
            previous = await self.db.get(AuthoredMetricDefinition, latest.id, populate_existing=True)
            if previous is None:
                raise AuthorConflict("Legacy definitions cannot be mixed with authored definitions")
            if (previous.workspace_id != workspace.id or previous.source_id != command.source_id
                or previous.reference_version_id != version.id or previous.reference_content_hash != version.content_hash
                or previous.scope != scope or latest.unit != command.unit or latest.currency != command.currency):
                raise AuthorConflict("Authored versions must retain reference scope and unit")
            # A corrupt previous record cannot silently become the parent of a new version.
            try:
                previous_template = Template(**previous.template)
                previous_command = AuthorCommand(
                    workspace.id, command.source_id, version.id, previous.request_id, metric.name,
                    latest.version - 1, command.scope, previous_template, latest.unit, latest.currency,
                    latest.version == 1,
                )
                previous_sql = render_template(command.scope, previous_template, version.schema_json, latest.unit, latest.currency)
            except (TypeError, ValueError) as exc:
                raise AuthorConflict("Previous authored definition is invalid") from exc
            _verify_origin(previous, latest, metric, version, previous.actor_user_id, previous_command, previous_sql)
        definition = MetricDefinition(metric_id=metric.id, version=(latest.version + 1 if latest else 1),
            sql=sql, normalized_sql_hash=_legacy_sql_hash(sql),
            unit=command.unit, currency=command.currency, lifecycle_state="active" if latest is None else "candidate")
        self.db.add(definition)
        await self.db.flush()
        self.db.add(AuthoredMetricDefinition(definition_id=definition.id, workspace_id=workspace.id,
            source_id=command.source_id, reference_version_id=version.id, reference_content_hash=version.content_hash,
            actor_user_id=actor_id, request_id=command.request_id, request_hash=request_hash,
            template_hash=digest(template), scope=scope, template=template))
        await self.db.flush()
        return definition
