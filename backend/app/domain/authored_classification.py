"""Dormant routing check on trusted, already loaded database projections only.

The caller must establish access and load both sides in one consistent snapshot.
None means confirmed absence, never a failed, filtered or skipped lookup. Never
construct these projections from client input. Classification does not verify
digests, SQL, source ownership, capture evidence or permission to execute.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
import re
from typing import Literal
from uuid import UUID

_SHA256 = re.compile(r"[0-9a-f]{64}")
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}")


@dataclass(frozen=True, slots=True)
class PersistedDefinition:
    id: UUID
    workspace_id: UUID  # From the owning Metric joined by metric_id.
    origin_kind: str | None  # Proposed immutable MetricDefinition column.


@dataclass(frozen=True, slots=True)
class PersistedOrigin:
    definition_id: UUID
    workspace_id: UUID
    source_id: UUID
    reference_version_id: UUID
    actor_user_id: UUID
    request_id: UUID
    reference_content_hash: str
    request_hash: str
    template_hash: str
    scope: dict
    template: dict


class DefinitionKind(Enum):
    LEGACY = "legacy"
    AUTHORED_REQUIRES_BINDING = "authored"


class ClassificationError(ValueError):
    """Block use of the definition. Never fall back to legacy on error."""


def _identifier(value: object) -> bool:
    return type(value) is str and _IDENTIFIER.fullmatch(value) is not None


def _scope_shape(scope: dict) -> bool:
    if type(scope) is not dict or scope.keys() != {
        "schema",
        "table",
        "grain",
        "report_start",
        "report_end",
    }:
        return False
    grain = scope["grain"]
    if not (
        _identifier(scope["schema"])
        and _identifier(scope["table"])
        and type(grain) is str
        and len(grain) <= 160
        and grain.strip()
    ):
        return False
    start, end = scope["report_start"], scope["report_end"]
    if not all(type(value) is str and len(value) == 10 for value in (start, end)):
        return False
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        return False
    return first.isoformat() == start and last.isoformat() == end and first <= last


def _template_shape(template: dict) -> bool:
    if type(template) is not dict or template.keys() != {
        "aggregate",
        "column",
        "filter_column",
        "filter_value",
    }:
        return False
    aggregate, column = template["aggregate"], template["column"]
    if type(aggregate) is not str or not (
        (aggregate == "count" and column is None) or (aggregate == "sum" and _identifier(column))
    ):
        return False
    key, value = template["filter_column"], template["filter_value"]
    if key is None:
        return value is None
    return (
        _identifier(key)
        and type(value) is str
        and 0 < len(value) <= 120
        and all(ord(char) >= 32 and char != ";" for char in value)
    )


def classify_definition(
    definition: PersistedDefinition, origin: PersistedOrigin | None
) -> DefinitionKind:
    """Route only explicit, consistent pairs. All other states block."""
    if (
        type(definition) is not PersistedDefinition
        or not isinstance(definition.id, UUID)
        or not isinstance(definition.workspace_id, UUID)
    ):
        raise ClassificationError("DEFINITION_INVALID")
    marker = definition.origin_kind
    if type(marker) is not str or marker not in ("legacy", "authored"):
        raise ClassificationError("ORIGIN_KIND_INVALID")
    if marker == "legacy":
        if origin is not None:
            raise ClassificationError("ORIGIN_UNEXPECTED")
        return DefinitionKind.LEGACY

    if origin is None:
        raise ClassificationError("ORIGIN_MISSING")
    if type(origin) is not PersistedOrigin:
        raise ClassificationError("ORIGIN_INVALID")
    ids = (
        origin.definition_id,
        origin.workspace_id,
        origin.source_id,
        origin.reference_version_id,
        origin.actor_user_id,
        origin.request_id,
    )
    hashes = (origin.reference_content_hash, origin.request_hash, origin.template_hash)
    if (
        not all(isinstance(value, UUID) for value in ids)
        or not all(type(value) is str and _SHA256.fullmatch(value) for value in hashes)
        or not _scope_shape(origin.scope)
        or not _template_shape(origin.template)
    ):
        raise ClassificationError("ORIGIN_INVALID")
    if origin.definition_id != definition.id or origin.workspace_id != definition.workspace_id:
        raise ClassificationError("ORIGIN_MISMATCH")
    return DefinitionKind.AUTHORED_REQUIRES_BINDING


def classify_for_replay(
    definition: PersistedDefinition, origin: PersistedOrigin | None
) -> Literal["LEGACY", "AUTHORED"]:
    """Return a replay gate label only. AUTHORED still requires full binding.

    Classification errors propagate. Neither label authorizes execution.
    """
    kind = classify_definition(definition, origin)
    if kind is DefinitionKind.LEGACY:
        return "LEGACY"
    if kind is DefinitionKind.AUTHORED_REQUIRES_BINDING:
        return "AUTHORED"
    raise ClassificationError("REPLAY_KIND_UNSUPPORTED")
