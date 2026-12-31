"""Synthetic persisted projections only. Run with pytest --noconftest."""

from dataclasses import asdict, replace
from uuid import UUID

import pytest

from app.domain.authored_classification import (
    ClassificationError,
    DefinitionKind,
    PersistedDefinition,
    PersistedOrigin,
    classify_definition,
    classify_for_replay,
)

AUTHORED = PersistedDefinition(UUID(int=1), UUID(int=2), "authored")
LEGACY = replace(AUTHORED, origin_kind="legacy")
ORIGIN = PersistedOrigin(
    definition_id=AUTHORED.id,
    workspace_id=AUTHORED.workspace_id,
    source_id=UUID(int=3),
    reference_version_id=UUID(int=4),
    actor_user_id=UUID(int=5),
    request_id=UUID(int=6),
    reference_content_hash="a" * 64,
    request_hash="b" * 64,
    template_hash="c" * 64,
    scope={
        "schema": "public",
        "table": "orders",
        "grain": "one row per order",
        "report_start": "2026-01-01",
        "report_end": "2026-01-31",
    },
    template={"aggregate": "count", "column": None, "filter_column": None, "filter_value": None},
)


def test_only_explicit_legacy_without_origin_takes_legacy_path():
    assert classify_definition(LEGACY, None) is DefinitionKind.LEGACY
    for unexpected in (ORIGIN, {}, False):
        with pytest.raises(ClassificationError, match="^ORIGIN_UNEXPECTED$"):
            classify_definition(LEGACY, unexpected)


def test_lost_authored_origin_blocks_even_after_successful_classification():
    assert classify_definition(AUTHORED, ORIGIN) is DefinitionKind.AUTHORED_REQUIRES_BINDING
    with pytest.raises(ClassificationError, match="^ORIGIN_MISSING$"):
        classify_definition(AUTHORED, None)


def test_structural_match_still_requires_binding_even_with_well_formed_hashes():
    template = {
        "aggregate": "sum",
        "column": "amount",
        "filter_column": "status",
        "filter_value": "paid",
    }
    origin = replace(ORIGIN, template=template)
    assert classify_definition(AUTHORED, origin) is DefinitionKind.AUTHORED_REQUIRES_BINDING


@pytest.mark.parametrize(
    "marker", [None, "", False, [], "LEGACY", "legacy ", "unknown", "authored_v2"]
)
@pytest.mark.parametrize("origin", [None, ORIGIN])
def test_invalid_marker_never_inferred_from_origin(marker, origin):
    with pytest.raises(ClassificationError, match="^ORIGIN_KIND_INVALID$"):
        classify_definition(replace(AUTHORED, origin_kind=marker), origin)


@pytest.mark.parametrize(
    "definition",
    [None, asdict(LEGACY), replace(LEGACY, id=None), replace(LEGACY, workspace_id="missing")],
)
def test_invalid_definition_cannot_claim_legacy(definition):
    with pytest.raises(ClassificationError, match="^DEFINITION_INVALID$"):
        classify_definition(definition, None)


@pytest.mark.parametrize("field", ["definition_id", "workspace_id"])
def test_wrong_definition_or_owner_workspace_blocks(field):
    with pytest.raises(ClassificationError, match="^ORIGIN_MISMATCH$"):
        classify_definition(AUTHORED, replace(ORIGIN, **{field: UUID(int=7)}))


@pytest.mark.parametrize("origin", [asdict(ORIGIN), False, [], "authored"])
def test_raw_assertions_are_not_persisted_projections(origin):
    with pytest.raises(ClassificationError, match="^ORIGIN_INVALID$"):
        classify_definition(AUTHORED, origin)


@pytest.mark.parametrize(
    "field",
    [
        "definition_id",
        "workspace_id",
        "source_id",
        "reference_version_id",
        "actor_user_id",
        "request_id",
    ],
)
def test_uuid_strings_are_not_coerced(field):
    with pytest.raises(ClassificationError, match="^ORIGIN_INVALID$"):
        classify_definition(AUTHORED, replace(ORIGIN, **{field: str(getattr(ORIGIN, field))}))


@pytest.mark.parametrize("field", ["reference_content_hash", "request_hash", "template_hash"])
@pytest.mark.parametrize("value", [None, "a" * 63, "A" * 64, "g" * 64, "a" * 64 + "\n"])
def test_bad_digest_shape_blocks(field, value):
    with pytest.raises(ClassificationError, match="^ORIGIN_INVALID$"):
        classify_definition(AUTHORED, replace(ORIGIN, **{field: value}))


@pytest.mark.parametrize(
    "changes",
    [
        {"scope": None},
        {"scope": {}},
        {"scope": ORIGIN.scope | {"extra": 1}},
        {"scope": ORIGIN.scope | {"table": []}},
        {"scope": ORIGIN.scope | {"grain": " "}},
        {"scope": ORIGIN.scope | {"report_start": "2026-02-30"}},
        {"scope": ORIGIN.scope | {"report_end": "2025-12-31"}},
        {"template": []},
        {"template": {"aggregate": "count"}},
        {"template": ORIGIN.template | {"aggregate": "unknown"}},
        {"template": ORIGIN.template | {"aggregate": "sum"}},
        {"template": ORIGIN.template | {"column": "amount"}},
        {"template": ORIGIN.template | {"filter_value": "paid"}},
        {"template": ORIGIN.template | {"filter_column": "status"}},
        {"template": ORIGIN.template | {"filter_column": "status", "filter_value": "x;y"}},
    ],
)
def test_malformed_persisted_json_blocks(changes):
    with pytest.raises(ClassificationError, match="^ORIGIN_INVALID$"):
        classify_definition(AUTHORED, replace(ORIGIN, **changes))


def test_replay_labels_come_from_successful_classification():
    assert classify_for_replay(LEGACY, None) == "LEGACY"
    assert classify_for_replay(AUTHORED, ORIGIN) == "AUTHORED"


@pytest.mark.parametrize(
    "definition, origin, reason",
    [
        (replace(LEGACY, origin_kind="LEGACY"), None, "ORIGIN_KIND_INVALID"),
        (replace(AUTHORED, origin_kind="AUTHORED"), ORIGIN, "ORIGIN_KIND_INVALID"),
        (replace(LEGACY, origin_kind=None), None, "ORIGIN_KIND_INVALID"),
        (replace(AUTHORED, origin_kind="unknown"), ORIGIN, "ORIGIN_KIND_INVALID"),
        (LEGACY, ORIGIN, "ORIGIN_UNEXPECTED"),
        (AUTHORED, None, "ORIGIN_MISSING"),
        (AUTHORED, replace(ORIGIN, request_hash="bad"), "ORIGIN_INVALID"),
        (AUTHORED, replace(ORIGIN, workspace_id=UUID(int=7)), "ORIGIN_MISMATCH"),
    ],
)
def test_replay_propagates_classification_errors(definition, origin, reason):
    with pytest.raises(ClassificationError, match=f"^{reason}$"):
        classify_for_replay(definition, origin)


@pytest.mark.parametrize("unexpected", ["legacy", "AUTHORED", None])
def test_replay_rejects_non_enum_classifier_results(monkeypatch, unexpected):
    monkeypatch.setattr(
        "app.domain.authored_classification.classify_definition", lambda *_: unexpected
    )
    with pytest.raises(ClassificationError, match="^REPLAY_KIND_UNSUPPORTED$"):
        classify_for_replay(AUTHORED, ORIGIN)
