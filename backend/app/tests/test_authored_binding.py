"""Synthetic metadata only; no SQL execution, DB, provider or filesystem reads."""

from dataclasses import asdict, replace
import hashlib
from uuid import uuid4

import pytest

from app.services.authored_binding import (
    BindingError,
    BoundDefinition,
    Capture,
    CaptureEvidence,
    Column,
    Definition,
    Origin,
    Source,
    Table,
    validate_comparison,
    validate_definition_binding,
)
from app.services.authored_definition_template import Scope, Template, digest, render_template


@pytest.fixture
def fixture():
    workspace, source_id, metric, actor = (uuid4() for _ in range(4))
    source = Source(source_id, workspace, "postgresql")
    table = Table("public", "sales", (Column("amount", "numeric"), Column("status", "text")))
    reference = Capture(uuid4(), source_id, "ready", "1" * 64, (table,))
    later = Capture(uuid4(), source_id, "ready", "2" * 64, (table,))

    def evidence(capture):
        return CaptureEvidence(
            capture.id,
            source.id,
            capture.content_hash,
            (("public", "sales"),),
            table,
            "3" * 64,
            "3" * 64,
        )

    scope = Scope("public", "sales", "one row per order", "2026-12-01", "2026-12-31")
    schema = {
        "tables": [
            {
                "schema": "public",
                "table": "sales",
                "columns": [
                    {"column_name": "amount", "data_type": "numeric"},
                    {"column_name": "status", "data_type": "text"},
                ],
            }
        ]
    }

    def bound(version, template):
        sql = render_template(scope, template, schema, "INR", "INR")
        definition = Definition(
            uuid4(),
            metric,
            workspace,
            "Revenue",
            version,
            sql,
            hashlib.sha256(" ".join(sql.split()).encode()).hexdigest(),
            "INR",
            "INR",
        )
        req_id = uuid4()
        command = {
            "workspace_id": str(workspace),
            "source_id": str(source_id),
            "reference_version_id": str(reference.id),
            "request_id": str(req_id),
            "metric_name": "Revenue",
            "expected_version": version - 1,
            "scope": asdict(scope),
            "template": asdict(template),
            "unit": "INR",
            "currency": "INR",
            "attest_existing_baseline": version == 1,
        }
        origin = Origin(
            definition.id,
            workspace,
            source_id,
            reference.id,
            reference.content_hash,
            actor,
            req_id,
            digest(
                {
                    "actor_user_id": str(actor),
                    "command": command,
                    "reference_content_hash": reference.content_hash,
                }
            ),
            digest(asdict(template)),
            scope,
            template,
        )
        return BoundDefinition(definition, origin, reference, evidence(reference))

    return (
        bound(1, Template("sum", "amount")),
        bound(2, Template("sum", "amount", "status", "paid")),
        source,
        reference,
        later,
        evidence(reference),
        evidence(later),
    )


def test_later_version_same_source_and_exact_binding_is_not_measured(fixture):
    old, new, source, reference, later, e0, e1 = fixture
    result = validate_comparison(old, new, source, reference, later, e0, e1)
    assert result.status == "BOUND_ATTESTED_ONLY"
    assert result.scope_verification == "ATTESTED_ONLY_NOT_MEASURED"
    assert len(result.cells) == 4
    assert result.cells[0].origin_digest == result.cells[2].origin_digest
    assert result.cells[1].origin_digest == result.cells[3].origin_digest
    assert result.cells[0].origin_digest != result.cells[1].origin_digest
    assert result.cells[0].dataset_digest == result.cells[1].dataset_digest
    assert result.cells[0].dataset_digest != result.cells[2].dataset_digest
    assert result == validate_comparison(old, new, source, reference, later, e0, e1)


def test_two_legacy_unchanged_and_mixed_denied_in_both_directions(fixture):
    old, new, source, reference, later, e0, e1 = fixture
    legacy_old, legacy_new = (
        BoundDefinition(old.definition, None),
        BoundDefinition(new.definition, None),
    )
    assert validate_definition_binding(legacy_old, source, later, None).status == "LEGACY_UNCHANGED"
    assert (
        validate_comparison(legacy_old, legacy_new, source, reference, later, None, None).status
        == "LEGACY_UNCHANGED"
    )
    for left, right in ((legacy_old, new), (old, legacy_new)):
        with pytest.raises(BindingError, match="MIXED_LEGACY_AUTHORED"):
            validate_comparison(left, right, source, reference, later, e0, e1)


@pytest.mark.parametrize(
    "scenario,code",
    [
        ("missing_witness", "WITNESS_REQUIRED"),
        ("missing_reference", "WITNESS_REQUIRED"),
        ("foreign_workspace", "DEFINITION_SCOPE_MISMATCH"),
        ("wrong_source", "DEFINITION_SCOPE_MISMATCH"),
        ("source_type", "DEFINITION_SCOPE_MISMATCH"),
        ("wrong_capture_source", "CAPTURE_SCOPE_MISMATCH"),
        ("wrong_witness_version", "CAPTURE_SCOPE_MISMATCH"),
        ("not_ready", "CAPTURE_NOT_READY"),
        ("manifest_hash", "MANIFEST_HASH_MISMATCH"),
        ("nonhex_hash", "MANIFEST_HASH_MISMATCH"),
        ("object_hash", "OBJECT_HASH_MISMATCH"),
        ("missing_table", "MANIFEST_TABLE_SCOPE_MISMATCH"),
        ("duplicate_table", "MANIFEST_TABLE_SCOPE_MISMATCH"),
        ("same_lowercase_table", "MANIFEST_TABLE_SCOPE_MISMATCH"),
        ("wrong_selected_table", "TABLE_MISMATCH"),
        ("physical_type", "PHYSICAL_SCHEMA_MISMATCH"),
        ("physical_duplicate", "PHYSICAL_SCHEMA_MISMATCH"),
        ("reference_schema_drift", "REFERENCE_SCHEMA_MISMATCH"),
        ("reference_hash", "REFERENCE_MISMATCH"),
        ("reference_version", "REFERENCE_MISMATCH"),
        ("reference_witness_object", "OBJECT_HASH_MISMATCH"),
        ("request_hash", "REQUEST_HASH_MISMATCH"),
        ("actor_tampered", "REQUEST_HASH_MISMATCH"),
        ("template_hash", "TEMPLATE_HASH_MISMATCH"),
        ("sql_tampered", "SQL_HASH_MISMATCH"),
        ("sql_hash", "SQL_HASH_MISMATCH"),
        ("invalid_hex", "ORIGIN_HASH_INVALID"),
        ("grain_tampered", "REQUEST_HASH_MISMATCH"),
        ("period_tampered", "REQUEST_HASH_MISMATCH"),
        ("unit_tampered", "REQUEST_HASH_MISMATCH"),
        ("version_invalid", "DEFINITION_VERSION_INVALID"),
    ],
)
def test_single_binding_denies_mismatch(fixture, scenario, code):
    old, _, source, reference, later, e0, evidence = fixture
    origin, definition = old.origin, old.definition
    assert origin is not None
    if scenario == "missing_witness":
        evidence = None
    elif scenario == "missing_reference":
        old = replace(old, reference_evidence=None)
    elif scenario == "foreign_workspace":
        source = replace(source, workspace_id=uuid4())
    elif scenario == "wrong_source":
        source = replace(source, id=uuid4())
    elif scenario == "source_type":
        source = replace(source, source_type="fixture")
    elif scenario == "wrong_capture_source":
        later = replace(later, source_id=uuid4())
    elif scenario == "wrong_witness_version":
        evidence = replace(evidence, version_id=uuid4())
    elif scenario == "not_ready":
        later = replace(later, status="pending")
    elif scenario == "manifest_hash":
        evidence = replace(evidence, observed_manifest_hash="7" * 64)
    elif scenario == "nonhex_hash":
        later = replace(later, content_hash="z" * 64)
        evidence = replace(evidence, observed_manifest_hash="z" * 64)
    elif scenario == "object_hash":
        evidence = replace(evidence, observed_object_hash="8" * 64)
    elif scenario == "missing_table":
        evidence = replace(evidence, manifest_tables=())
    elif scenario == "duplicate_table":
        evidence = replace(evidence, manifest_tables=evidence.manifest_tables * 2)
    elif scenario == "same_lowercase_table":
        additional = replace(later.tables[0], schema="other", table="SALES")
        later = replace(later, tables=(*later.tables, additional))
        evidence = replace(
            evidence, manifest_tables=(*evidence.manifest_tables, ("other", "SALES"))
        )
    elif scenario == "wrong_selected_table":
        evidence = replace(
            evidence, selected_table=replace(evidence.selected_table, schema="other")
        )
    elif scenario == "physical_type":
        evidence = replace(
            evidence,
            selected_table=replace(
                evidence.selected_table,
                columns=(Column("amount", "text"), Column("status", "text")),
            ),
        )
    elif scenario == "physical_duplicate":
        evidence = replace(
            evidence,
            selected_table=replace(
                evidence.selected_table, columns=evidence.selected_table.columns * 2
            ),
        )
    elif scenario == "reference_schema_drift":
        changed = replace(
            later.tables[0], columns=(Column("amount", "integer"), Column("status", "text"))
        )
        later = replace(later, tables=(changed,))
        evidence = replace(evidence, selected_table=changed)
    elif scenario == "reference_hash":
        old = replace(old, origin=replace(origin, reference_content_hash="9" * 64))
    elif scenario == "reference_version":
        old = replace(old, origin=replace(origin, reference_version_id=uuid4()))
    elif scenario == "reference_witness_object":
        old = replace(old, reference_evidence=replace(e0, observed_object_hash="9" * 64))
    elif scenario == "request_hash":
        old = replace(old, origin=replace(origin, request_hash="a" * 64))
    elif scenario == "actor_tampered":
        old = replace(old, origin=replace(origin, actor_user_id=uuid4()))
    elif scenario == "template_hash":
        old = replace(old, origin=replace(origin, template_hash="a" * 64))
    elif scenario == "sql_tampered":
        old = replace(old, definition=replace(definition, sql="SELECT 0"))
    elif scenario == "sql_hash":
        old = replace(old, definition=replace(definition, sql_hash="a" * 64))
    elif scenario == "invalid_hex":
        old = replace(old, definition=replace(definition, sql_hash="z" * 64))
    elif scenario == "grain_tampered":
        old = replace(old, origin=replace(origin, scope=replace(origin.scope, grain="other")))
    elif scenario == "period_tampered":
        old = replace(
            old, origin=replace(origin, scope=replace(origin.scope, report_end="2027-01-01"))
        )
    elif scenario == "unit_tampered":
        old = replace(old, definition=replace(definition, unit="USD", currency="USD"))
    elif scenario == "version_invalid":
        old = replace(old, definition=replace(definition, version=0))
    with pytest.raises(BindingError, match=code):
        validate_definition_binding(old, source, later, evidence)


@pytest.mark.parametrize(
    "scenario,code",
    [
        ("different_metric", "COMPARISON_METRIC_UNIT_MISMATCH"),
        ("different_currency", "COMPARISON_METRIC_UNIT_MISMATCH"),
        ("different_grain", "COMPARISON_ORIGIN_MISMATCH"),
        ("different_reference", "COMPARISON_ORIGIN_MISMATCH"),
        ("different_period", "COMPARISON_ORIGIN_MISMATCH"),
        ("second_witness_wrong", "MANIFEST_HASH_MISMATCH"),
    ],
)
def test_comparison_checks_all_pairs(fixture, scenario, code):
    old, new, source, reference, later, e0, e1 = fixture
    origin = new.origin
    assert origin is not None
    if scenario == "different_metric":
        new = replace(new, definition=replace(new.definition, metric_id=uuid4()))
    elif scenario == "different_currency":
        new = replace(new, definition=replace(new.definition, currency="USD"))
    elif scenario == "different_grain":
        new = replace(new, origin=replace(origin, scope=replace(origin.scope, grain="other")))
    elif scenario == "different_reference":
        new = replace(new, origin=replace(origin, reference_version_id=uuid4()))
    elif scenario == "different_period":
        new = replace(
            new, origin=replace(origin, scope=replace(origin.scope, report_start="2026-12-02"))
        )
    elif scenario == "second_witness_wrong":
        e1 = replace(e1, observed_manifest_hash="a" * 64)
    with pytest.raises(BindingError, match=code):
        validate_comparison(old, new, source, reference, later, e0, e1)


@pytest.mark.parametrize(
    "scenario,code",
    [
        ("same_definition", "COMPARISON_DEFINITION_ORDER_INVALID"),
        ("equal_version", "COMPARISON_DEFINITION_ORDER_INVALID"),
        ("reverse_version", "COMPARISON_DEFINITION_ORDER_INVALID"),
        ("boolean_version", "COMPARISON_DEFINITION_ORDER_INVALID"),
        ("same_capture", "COMPARISON_CAPTURE_IDS_IDENTICAL"),
    ],
)
def test_rejects_noop_identity_or_revision_corruption(fixture, scenario, code):
    old, new, source, reference, later, e0, e1 = fixture
    if scenario == "same_definition":
        new = old
    elif scenario == "equal_version":
        new = replace(new, definition=replace(new.definition, version=old.definition.version))
    elif scenario == "reverse_version":
        old, new = new, old
    elif scenario == "boolean_version":
        old = replace(old, definition=replace(old.definition, version=True))
    elif scenario == "same_capture":
        later, e1 = reference, e0
    with pytest.raises(BindingError, match=code):
        validate_comparison(old, new, source, reference, later, e0, e1)


def test_distinct_capture_same_content_is_not_false_identity_rejection(fixture):
    old, new, source, reference, later, e0, e1 = fixture
    later = replace(later, content_hash=reference.content_hash)
    e1 = replace(e1, observed_manifest_hash=e0.observed_manifest_hash)
    result = validate_comparison(old, new, source, reference, later, e0, e1)
    assert result.status == "BOUND_ATTESTED_ONLY"
    assert result.cells[0].dataset_digest != result.cells[2].dataset_digest
    assert result.scope_verification == "ATTESTED_ONLY_NOT_MEASURED"
