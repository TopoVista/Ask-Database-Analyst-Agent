"""Pure dormant authored-definition binding validation.

No authorization, database, storage reads, SQL execution or provider calls.
The consumer must load authorized rows and derive capture evidence independently
from verified manifest/object bytes and inspected physical schemas. A trusted
adapter must compute observed hashes from actual bytes, obtain expected object
hash from the verified selected manifest entry, and normalize inspected physical
types only if unambiguous. Never copy expected hashes into observed fields or
create evidence from a client assertion. A successful binding is structural,
not permission to execute and not measured grain/period.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import re
from uuid import UUID

from app.services.authored_definition_template import Scope, Template, digest, render_template

_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


class BindingError(ValueError):
    """Stable machine-readable reason; excludes private values."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class Column:
    name: str
    data_type: str


@dataclass(frozen=True)
class Table:
    schema: str
    table: str
    columns: tuple[Column, ...]


@dataclass(frozen=True)
class Source:
    id: UUID
    workspace_id: UUID
    source_type: str


@dataclass(frozen=True)
class Capture:
    id: UUID
    source_id: UUID
    status: str
    content_hash: str
    tables: tuple[Table, ...]  # retained server-owned schema metadata


@dataclass(frozen=True)
class CaptureEvidence:
    """Independent caller-observed witness, not a DB row or an HTTP input.

    Manifest identity binds all tables; actual selected object hash and
    inspected physical schema bind the exact object materialized by the caller.
    Object hash expected from the verified manifest, observed from actual bytes.
    The helper compares identity/witness values; it does not perform these reads.
    """

    version_id: UUID
    source_id: UUID
    observed_manifest_hash: str
    manifest_tables: tuple[tuple[str, str], ...]
    selected_table: Table
    expected_object_hash: str
    observed_object_hash: str


@dataclass(frozen=True)
class Definition:
    id: UUID
    metric_id: UUID
    workspace_id: UUID
    metric_name: str
    version: int
    sql: str
    sql_hash: str
    unit: str
    currency: str | None


@dataclass(frozen=True)
class Origin:
    definition_id: UUID
    workspace_id: UUID
    source_id: UUID
    reference_version_id: UUID
    reference_content_hash: str
    actor_user_id: UUID
    request_id: UUID
    request_hash: str
    template_hash: str
    scope: Scope
    template: Template


@dataclass(frozen=True)
class BoundDefinition:
    definition: Definition
    origin: Origin | None
    reference: Capture | None = None
    reference_evidence: CaptureEvidence | None = None


@dataclass(frozen=True)
class Binding:
    status: str
    origin_digest: str | None = None
    dataset_digest: str | None = None
    # Scope has no validated key/actual date witness in the dormant foundation.
    scope_verification: str = "NOT_APPLICABLE"


@dataclass(frozen=True)
class Comparison:
    status: str
    cells: tuple[Binding, ...] = ()
    scope_verification: str = "NOT_APPLICABLE"


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise BindingError(code)


def _sha(value: str) -> bool:
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def _schema(tables: tuple[Table, ...]) -> dict:
    return {
        "tables": [
            {
                "schema": table.schema,
                "table": table.table,
                "columns": [
                    {"column_name": column.name, "data_type": column.data_type}
                    for column in table.columns
                ],
            }
            for table in tables
        ]
    }


def _table_key(table: Table) -> tuple[str, str]:
    return table.schema, table.table


def _verified_table(
    capture: Capture, evidence: CaptureEvidence, source: Source, scope: Scope
) -> Table:
    _require(
        capture.source_id == source.id
        and evidence.source_id == source.id
        and evidence.version_id == capture.id,
        "CAPTURE_SCOPE_MISMATCH",
    )
    _require(capture.status == "ready", "CAPTURE_NOT_READY")
    _require(
        _sha(capture.content_hash)
        and _sha(evidence.observed_manifest_hash)
        and evidence.observed_manifest_hash == capture.content_hash,
        "MANIFEST_HASH_MISMATCH",
    )
    _require(
        _sha(evidence.expected_object_hash)
        and _sha(evidence.observed_object_hash)
        and evidence.expected_object_hash == evidence.observed_object_hash,
        "OBJECT_HASH_MISMATCH",
    )
    identities = tuple(map(_table_key, capture.tables))
    manifest = evidence.manifest_tables
    # Current execution exposes lowercase table names without schema qualification.
    _require(
        len(set(identities)) == len(identities)
        and len(set(manifest)) == len(manifest)
        and set(identities) == set(manifest)
        and len({name.lower() for _, name in identities}) == len(identities),
        "MANIFEST_TABLE_SCOPE_MISMATCH",
    )
    selected = (scope.schema, scope.table)
    _require(
        selected in identities and _table_key(evidence.selected_table) == selected, "TABLE_MISMATCH"
    )
    retained = next(table for table in capture.tables if _table_key(table) == selected)
    # Strict exact type/name parity for selected table; no coercion, no raw rows.
    columns = retained.columns
    _require(
        bool(columns)
        and len({c.name.lower() for c in columns}) == len(columns)
        and len({c.name.lower() for c in evidence.selected_table.columns})
        == len(evidence.selected_table.columns)
        and set(columns) == set(evidence.selected_table.columns),
        "PHYSICAL_SCHEMA_MISMATCH",
    )
    return retained


def validate_definition_binding(
    bound: BoundDefinition,
    source: Source,
    capture: Capture,
    evidence: CaptureEvidence | None,
) -> Binding:
    """Legacy is untouched. Authored metadata is fail-closed.

    With a matching witness, returns BOUND_ATTESTED_ONLY. Consumers must not turn
    this into a claim of measured/report-period validity or automatic approval.
    """
    origin, definition = bound.origin, bound.definition
    if origin is None:
        return Binding("LEGACY_UNCHANGED")
    _require(
        bound.reference is not None
        and bound.reference_evidence is not None
        and evidence is not None,
        "WITNESS_REQUIRED",
    )
    reference, ref_evidence = bound.reference, bound.reference_evidence
    assert reference is not None and ref_evidence is not None and evidence is not None
    _require(
        definition.id == origin.definition_id
        and definition.workspace_id == origin.workspace_id == source.workspace_id
        and source.id == origin.source_id
        and source.source_type == "postgresql",
        "DEFINITION_SCOPE_MISMATCH",
    )
    _require(
        origin.reference_version_id == reference.id
        and _sha(origin.reference_content_hash)
        and origin.reference_content_hash == reference.content_hash,
        "REFERENCE_MISMATCH",
    )
    _require(
        _sha(definition.sql_hash) and _sha(origin.template_hash) and _sha(origin.request_hash),
        "ORIGIN_HASH_INVALID",
    )
    _require(
        type(definition.version) is int and definition.version > 0, "DEFINITION_VERSION_INVALID"
    )
    _require(digest(asdict(origin.template)) == origin.template_hash, "TEMPLATE_HASH_MISMATCH")
    # Same actor+canonical command digest used by hardened dormant foundation.
    command = {
        "workspace_id": str(origin.workspace_id),
        "source_id": str(origin.source_id),
        "reference_version_id": str(origin.reference_version_id),
        "request_id": str(origin.request_id),
        "metric_name": definition.metric_name,
        "expected_version": definition.version - 1,
        "scope": asdict(origin.scope),
        "template": asdict(origin.template),
        "unit": definition.unit,
        "currency": definition.currency,
        "attest_existing_baseline": definition.version == 1,
    }
    _require(
        digest(
            {
                "actor_user_id": str(origin.actor_user_id),
                "command": command,
                "reference_content_hash": origin.reference_content_hash,
            }
        )
        == origin.request_hash,
        "REQUEST_HASH_MISMATCH",
    )
    ref_table = _verified_table(reference, ref_evidence, source, origin.scope)
    current_table = _verified_table(capture, evidence, source, origin.scope)
    _require(set(ref_table.columns) == set(current_table.columns), "REFERENCE_SCHEMA_MISMATCH")
    try:
        expected = render_template(
            origin.scope,
            origin.template,
            _schema(reference.tables),
            definition.unit,
            definition.currency,
        )
        current = render_template(
            origin.scope,
            origin.template,
            _schema(capture.tables),
            definition.unit,
            definition.currency,
        )
    except (TypeError, ValueError) as exc:
        raise BindingError("TEMPLATE_INVALID") from exc
    _require(
        expected == current == definition.sql
        and hashlib.sha256(" ".join(expected.split()).encode()).hexdigest() == definition.sql_hash,
        "SQL_HASH_MISMATCH",
    )
    # Digest is stable and does not include user-provided names or raw source data in output.
    origin_digest = digest(
        {
            "version": "authored-binding-v1",
            "definition_id": str(definition.id),
            "metric_id": str(definition.metric_id),
            "source": str(source.id),
            "reference_id": str(reference.id),
            "reference_hash": reference.content_hash,
            "template_hash": origin.template_hash,
            "request_hash": origin.request_hash,
            "sql_hash": definition.sql_hash,
            "unit": definition.unit,
            "currency": definition.currency,
        }
    )
    dataset_digest = digest(
        {
            "version": "authored-capture-v1",
            "dataset_id": str(capture.id),
            "manifest_hash": evidence.observed_manifest_hash,
            "object_hash": evidence.observed_object_hash,
            "schema": current_table.schema,
            "table": current_table.table,
            "columns": sorted((column.name, column.data_type) for column in current_table.columns),
        }
    )
    return Binding(
        "BOUND_ATTESTED_ONLY", origin_digest, dataset_digest, "ATTESTED_ONLY_NOT_MEASURED"
    )


def validate_comparison(
    old: BoundDefinition,
    new: BoundDefinition,
    source: Source,
    old_capture: Capture,
    new_capture: Capture,
    old_evidence: CaptureEvidence | None,
    new_evidence: CaptureEvidence | None,
) -> Comparison:
    """Validate distinct ordered definition revisions and distinct captures.

    Capture metadata in this pure helper does not supply capture chronology.
    A trusted adapter must establish that order from persisted capture times
    or version relationships; distinct IDs alone are not evidence of chronology.
    Equal content hashes across distinct captures may represent unchanged data.
    """
    if old.origin is None and new.origin is None:
        return Comparison("LEGACY_UNCHANGED")
    _require(old.origin is not None and new.origin is not None, "MIXED_LEGACY_AUTHORED")
    assert old.origin is not None and new.origin is not None
    _require(
        old.definition.id != new.definition.id
        and type(old.definition.version) is int
        and type(new.definition.version) is int
        and 0 < old.definition.version < new.definition.version,
        "COMPARISON_DEFINITION_ORDER_INVALID",
    )
    _require(old_capture.id != new_capture.id, "COMPARISON_CAPTURE_IDS_IDENTICAL")
    _require(
        old.definition.metric_id == new.definition.metric_id
        and old.definition.workspace_id == new.definition.workspace_id
        and (old.definition.unit, old.definition.currency)
        == (new.definition.unit, new.definition.currency),
        "COMPARISON_METRIC_UNIT_MISMATCH",
    )
    _require(
        old.origin.scope == new.origin.scope
        and old.origin.source_id == new.origin.source_id
        and old.origin.reference_version_id == new.origin.reference_version_id
        and old.origin.reference_content_hash == new.origin.reference_content_hash,
        "COMPARISON_ORIGIN_MISMATCH",
    )
    cells = tuple(
        validate_definition_binding(definition, source, capture, evidence)
        for capture, evidence in ((old_capture, old_evidence), (new_capture, new_evidence))
        for definition in (old, new)
    )
    return Comparison("BOUND_ATTESTED_ONLY", cells, "ATTESTED_ONLY_NOT_MEASURED")
