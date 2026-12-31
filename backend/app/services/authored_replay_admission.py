"""Replay-only binding coordinator and deliberately closed activation gate.

This draft never executes authored SQL. A trusted adapter must eventually hand
the exact verified bytes to the bounded executor under a common deadline.
The existing executor re-reads objects and cannot provide that identity yet.
All consumers (including observation, shadow, lineage and receipts) must have
parity before authoring is exposed. Authorization is always outside this module.
Current database schema has no durable authored-kind marker; origin-row absence
does not prove legacy. Do not wire this module to a consumer until migration,
kind/origin correspondence constraints, and deletion/upgrade tests establish an
authoritative classification. No caller-provided request flag is a marker.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.services.authored_binding import (
    BoundDefinition,
    Comparison,
    Definition,
    Origin,
    Source,
    validate_comparison,
)
from app.services.authored_capture_witness import (
    BoundedReader,
    RetainedCapture,
    inspect_capture,
    verify_capture_chronology,
    verify_reference_compatibility,
)


class AuthoredReplayBlocked(ValueError):
    """Safe explanatory message; no source identity or private values."""


def require_legacy_replay(
    definition_ids: set[UUID], durable_kinds: dict[UUID, str], authored_ids: set[UUID]
) -> None:
    """Staged policy for future trusted persistent kind/origin classification.

    The marker is not currently present in the model. Never synthesize LEGACY
    from missing provenance, or trust a client-provided kind. All IDs must be
    classified by the future durable database invariant.
    """
    if not definition_ids or set(durable_kinds) != definition_ids:
        raise AuthoredReplayBlocked("Replay provenance is inconsistent.")
    if any(kind not in {"LEGACY", "AUTHORED"} for kind in durable_kinds.values()):
        raise AuthoredReplayBlocked("Replay definition kind is unavailable.")
    expected_authored = {key for key, kind in durable_kinds.items() if kind == "AUTHORED"}
    if expected_authored != authored_ids:
        raise AuthoredReplayBlocked("Replay kind and provenance do not match.")
    if not expected_authored:
        return
    if expected_authored != definition_ids:
        raise AuthoredReplayBlocked("Legacy and authored metric definitions cannot be mixed.")
    raise AuthoredReplayBlocked(
        "Authored metric replay is not enabled; verified-byte execution is pending."
    )


@dataclass(frozen=True)
class ReplayDefinitionInput:
    definition: Definition
    durable_kind: str | None
    origin: Origin | None
    reference: RetainedCapture | None = None


def inspect_authored_comparison(
    reader: BoundedReader,
    source: Source,
    old: ReplayDefinitionInput,
    new: ReplayDefinitionInput,
    old_capture: RetainedCapture,
    new_capture: RetainedCapture,
) -> Comparison:
    """Dormant inspect-only composition, for authorized retained input adapters.

    No executor or storage configuration. The injected bounded reader is not
    called on legacy, mixed or inconsistent identity/scope. A successful result
    is BOUND_ATTESTED_ONLY, not execution permission or measured grain/period.
    """
    for item in (old, new):
        if item.durable_kind not in {"LEGACY", "AUTHORED"}:
            raise AuthoredReplayBlocked("Replay definition kind is unavailable.")
        if (item.durable_kind == "AUTHORED") != (item.origin is not None):
            raise AuthoredReplayBlocked("Replay kind and provenance do not match.")
    if old.durable_kind == "LEGACY" and new.durable_kind == "LEGACY":
        return Comparison("LEGACY_UNCHANGED")
    if old.durable_kind != new.durable_kind:
        raise AuthoredReplayBlocked("Legacy and authored metric definitions cannot be mixed.")
    assert old.origin is not None and new.origin is not None
    if old.reference is None or new.reference is None:
        raise AuthoredReplayBlocked("Authored reference evidence is unavailable.")
    for item in (old, new):
        origin, ref = item.origin, item.reference
        assert origin is not None and ref is not None
        if (
            item.definition.id != origin.definition_id
            or item.definition.workspace_id != origin.workspace_id
            or origin.workspace_id != source.workspace_id
            or origin.source_id != source.id
            or ref.capture.source_id != source.id
            or ref.capture.id != origin.reference_version_id
            or ref.capture.content_hash != origin.reference_content_hash
        ):
            raise AuthoredReplayBlocked("Authored reference scope does not match.")
    if (
        source.source_type != "postgresql"
        or old_capture.capture.source_id != source.id
        or new_capture.capture.source_id != source.id
        or old.origin.scope != new.origin.scope
        or old.origin.reference_version_id != new.origin.reference_version_id
        or old.origin.reference_content_hash != new.origin.reference_content_hash
        or old.definition.metric_id != new.definition.metric_id
        or (old.definition.unit, old.definition.currency)
        != (new.definition.unit, new.definition.currency)
    ):
        raise AuthoredReplayBlocked("Authored comparison scope does not match.")
    if (
        old.definition.id == new.definition.id
        or type(old.definition.version) is not int
        or type(new.definition.version) is not int
        or not 0 < old.definition.version < new.definition.version
        or old_capture.capture.id == new_capture.capture.id
    ):
        raise AuthoredReplayBlocked("Distinct ordered definitions and captures are required.")
    # Identical reference identity is still read for each definition; neither
    # witness is substituted from expected metadata. Execution must reuse actual
    # verified bytes under a shared deadline; this inspector does not establish
    # that property and therefore cannot open the activation gate.
    old_ref = inspect_capture(reader, source, old.reference, old.origin.scope)
    new_ref = inspect_capture(reader, source, new.reference, new.origin.scope)
    before = inspect_capture(reader, source, old_capture, old.origin.scope)
    after = inspect_capture(reader, source, new_capture, new.origin.scope)
    verify_capture_chronology(before, after)
    for ref in (old_ref, new_ref):
        for target in (before, after):
            verify_reference_compatibility(ref, target)
    return validate_comparison(
        BoundDefinition(old.definition, old.origin, old.reference.capture, old_ref.evidence),
        BoundDefinition(new.definition, new.origin, new.reference.capture, new_ref.evidence),
        source,
        old_capture.capture,
        new_capture.capture,
        before.evidence,
        after.evidence,
    )
