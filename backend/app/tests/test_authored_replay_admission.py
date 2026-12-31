"""Dormant admission gate; synthetic in-memory metadata/Parquet only."""

from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import hashlib
from uuid import uuid4

import pytest

from app.services.authored_binding import Definition, Origin, Source
from app.services.authored_definition_template import Scope, Template, digest, render_template
from app.services.authored_replay_admission import (
    AuthoredReplayBlocked,
    ReplayDefinitionInput,
    inspect_authored_comparison,
    require_legacy_replay,
)
from app.tests.test_authored_capture_witness import Reader, make_capture


def test_only_durable_legacy_classification_can_bypass_dormant_gate():
    old, new = uuid4(), uuid4()
    ids = {old, new}
    require_legacy_replay(ids, {old: "LEGACY", new: "LEGACY"}, set())
    cases = [
        ({}, set(), "inconsistent"),
        ({old: "LEGACY"}, set(), "inconsistent"),
        ({old: "LEGACY", new: "UNKNOWN"}, set(), "kind is unavailable"),
        ({old: "AUTHORED", new: "AUTHORED"}, set(), "do not match"),
        ({old: "AUTHORED", new: "AUTHORED"}, {old}, "do not match"),
        ({old: "LEGACY", new: "LEGACY"}, {old}, "do not match"),
        ({old: "LEGACY", new: "AUTHORED"}, {new}, "cannot be mixed"),
        ({old: "AUTHORED", new: "AUTHORED"}, ids, "not enabled"),
    ]
    for kinds, origins, message in cases:
        with pytest.raises(AuthoredReplayBlocked, match=message):
            require_legacy_replay(ids, kinds, origins)


def test_dormant_inspector_uses_actual_capture_witness_but_never_enables_execution():
    source = Source(uuid4(), uuid4(), "postgresql")
    reader = Reader()
    when = datetime(2026, 12, 1, tzinfo=timezone.utc)
    reference = make_capture(source, reader, when)
    later = make_capture(source, reader, when + timedelta(days=1))
    scope = Scope("public", "sales", "one row per order", "2026-12-01", "2026-12-31")
    actor, metric = uuid4(), uuid4()

    def authored(version, template):
        def_id, request_id = uuid4(), uuid4()
        sql = render_template(scope, template, reference.schema_json, "INR", "INR")
        definition = Definition(
            def_id,
            metric,
            source.workspace_id,
            "Revenue",
            version,
            sql,
            hashlib.sha256(" ".join(sql.split()).encode()).hexdigest(),
            "INR",
            "INR",
        )
        cmd = {
            "workspace_id": str(source.workspace_id),
            "source_id": str(source.id),
            "reference_version_id": str(reference.capture.id),
            "request_id": str(request_id),
            "metric_name": "Revenue",
            "expected_version": version - 1,
            "scope": asdict(scope),
            "template": asdict(template),
            "unit": "INR",
            "currency": "INR",
            "attest_existing_baseline": version == 1,
        }
        origin = Origin(
            def_id,
            source.workspace_id,
            source.id,
            reference.capture.id,
            reference.capture.content_hash,
            actor,
            request_id,
            digest(
                {
                    "actor_user_id": str(actor),
                    "command": cmd,
                    "reference_content_hash": reference.capture.content_hash,
                }
            ),
            digest(asdict(template)),
            scope,
            template,
        )
        return ReplayDefinitionInput(definition, "AUTHORED", origin, reference)

    old = authored(1, Template("sum", "amount"))
    new = authored(2, Template("sum", "amount", "status", "paid"))
    # All legacy performs no reader call, mixed denied.
    legacy = replace(old, durable_kind="LEGACY", origin=None, reference=None)
    assert (
        inspect_authored_comparison(reader, source, legacy, legacy, reference, reference).status
        == "LEGACY_UNCHANGED"
    )
    with pytest.raises(AuthoredReplayBlocked, match="cannot be mixed"):
        inspect_authored_comparison(reader, source, legacy, new, reference, later)
    with pytest.raises(AuthoredReplayBlocked, match="kind is unavailable"):
        inspect_authored_comparison(
            reader, source, replace(legacy, durable_kind=None), new, reference, later
        )
    with pytest.raises(AuthoredReplayBlocked, match="do not match"):
        inspect_authored_comparison(
            reader, source, replace(old, origin=None), new, reference, later
        )
    with pytest.raises(AuthoredReplayBlocked, match="do not match"):
        inspect_authored_comparison(
            reader, source, replace(old, durable_kind="LEGACY"), new, reference, later
        )
    assert reader.calls == []
    result = inspect_authored_comparison(reader, source, old, new, reference, later)
    assert result.status == "BOUND_ATTESTED_ONLY" and len(result.cells) == 4
    assert result.scope_verification == "ATTESTED_ONLY_NOT_MEASURED"
    assert len(reader.calls) == 8
    # Even verified binding cannot open the execution gate.
    with pytest.raises(AuthoredReplayBlocked, match="not enabled"):
        require_legacy_replay(
            {old.definition.id, new.definition.id},
            {old.definition.id: "AUTHORED", new.definition.id: "AUTHORED"},
            {old.definition.id, new.definition.id},
        )
