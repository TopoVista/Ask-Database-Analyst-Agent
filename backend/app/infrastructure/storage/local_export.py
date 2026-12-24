"""Bounded, read-only preservation archive for one existing local snapshot.

This does not migrate storage, restore snapshots, recapture a source, or write
metadata. The caller must authorize workspace ownership before invoking it.
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
from uuid import UUID
import zipfile

MAX_EXPORT_BYTES = 8 * 1024 * 1024
MAX_MANIFEST_BYTES = 256 * 1024
MAX_OBJECTS = 64


class SnapshotExportUnavailable(ValueError):
    """Existing immutable evidence is unavailable or inconsistent."""


class SnapshotExportTooLarge(ValueError):
    """Snapshot exceeds this bounded free-tier export."""


def _valid_count(value: object) -> bool:
    return type(value) is int and value >= 0


def _sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def export_local_snapshot(
    root: str, workspace_id: UUID, source_id: UUID, version_id: UUID,
    source_type: str, manifest_uri: str, content_hash: str, byte_size: int,
    row_count: int,
) -> bytes:
    """Return a ZIP of exact stored bytes; reject missing/corrupt/oversized input.

    The supplied IDs and metadata come from the authorized DB, not request paths.
    A snapshot may still be valid but too large for this bounded export.
    """
    if not _valid_count(byte_size) or not _valid_count(row_count):
        raise SnapshotExportUnavailable("Snapshot metadata is invalid.")
    if byte_size > MAX_EXPORT_BYTES:
        raise SnapshotExportTooLarge("Snapshot exceeds the 8 MiB local export limit.")
    if not isinstance(content_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", content_hash):
        raise SnapshotExportUnavailable("Snapshot metadata is invalid.")
    root_path = Path(root).resolve()
    expected_legacy_parent = f"workspaces/{workspace_id}/sources/{source_id}/versions/{version_id}"
    if source_type == "postgresql":
        prefix = f"workspaces/{workspace_id}/a/"
        try:
            parts = PurePosixPath(manifest_uri).parts
            if len(parts) != 5 or not manifest_uri.startswith(prefix):
                raise ValueError
            attempt_id = UUID(parts[3])
            parent = f"{prefix}{attempt_id}"
            if manifest_uri != f"{parent}/manifest.json":
                raise ValueError
        except (TypeError, ValueError, AttributeError) as exc:
            raise SnapshotExportUnavailable("Snapshot manifest reference is invalid.") from exc
    elif source_type in {"fixture", "import"}:
        parent = expected_legacy_parent
        if manifest_uri != f"{parent}/manifest.json":
            raise SnapshotExportUnavailable("Snapshot manifest reference is invalid.")
    else:
        raise SnapshotExportUnavailable("This source type has no supported local export format.")

    remaining = MAX_EXPORT_BYTES
    output = io.BytesIO()
    inventory = []

    def read(key: str, limit: int, expected_size: int | None = None, expected_sha: str | None = None) -> bytes:
        nonlocal remaining
        # All keys come from the generated IDs and validated fixed formats below.
        # Never resolve a symlinked path or a key outside the verified root.
        candidate = root_path.joinpath(*PurePosixPath(key).parts)
        try:
            resolved = candidate.resolve(strict=True)
            if root_path not in resolved.parents or resolved != candidate or not resolved.is_file():
                raise SnapshotExportUnavailable("Snapshot object is unavailable or invalid.")
            size = resolved.stat().st_size
            effective_limit = min(limit, remaining)
            if size > effective_limit:
                raise SnapshotExportTooLarge("Snapshot exceeds the 8 MiB local export limit.")
            if expected_size is not None and size != expected_size:
                raise SnapshotExportUnavailable("Snapshot object size or hash does not match retained evidence.")
            with resolved.open("rb") as handle:
                body = handle.read(effective_limit + 1)
        except (SnapshotExportUnavailable, SnapshotExportTooLarge):
            raise
        except (OSError, RuntimeError) as exc:
            raise SnapshotExportUnavailable("Snapshot object is unavailable or invalid.") from exc
        if len(body) > effective_limit:
            raise SnapshotExportTooLarge("Snapshot exceeds the 8 MiB local export limit.")
        digest = _sha(body)
        if len(body) != size or (expected_sha is not None and digest != expected_sha):
            raise SnapshotExportUnavailable("Snapshot object size or hash does not match retained evidence.")
        remaining -= len(body)
        inventory.append({"key": key, "bytes": len(body), "sha256": digest})
        return body

    def json_object(body: bytes) -> dict:
        try:
            value = json.loads(body)
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise SnapshotExportUnavailable("Snapshot manifest is invalid.") from exc
        if not isinstance(value, dict):
            raise SnapshotExportUnavailable("Snapshot manifest is invalid.")
        return value

    manifest_body = read(manifest_uri, MAX_MANIFEST_BYTES, expected_sha=content_hash)
    manifest = json_object(manifest_body)
    if not _valid_count(manifest.get("row_count")) or manifest["row_count"] != row_count:
        raise SnapshotExportUnavailable("Snapshot manifest row count does not match retained evidence.")

    def checked_object(entry: object, key: str) -> tuple[int, str]:
        if (
            not isinstance(entry, dict) or entry.get("key") != key
            or not _valid_count(entry.get("bytes"))
            or not isinstance(entry.get("sha256"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"])
        ):
            raise SnapshotExportUnavailable("Snapshot manifest contains an invalid object reference.")
        return entry["bytes"], entry["sha256"]

    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr(manifest_uri, manifest_body)
        actual_bytes = 0
        if source_type == "postgresql":
            if (
                type(manifest.get("format_version")) is not int or manifest["format_version"] != 2
                or manifest.get("source_id") != str(source_id)
                or manifest.get("attempt_id") != str(attempt_id)
                or not _valid_count(manifest.get("byte_size")) or manifest["byte_size"] != byte_size
            ):
                raise SnapshotExportUnavailable("Snapshot manifest identity does not match retained evidence.")
            tables = manifest.get("tables")
            if not isinstance(tables, list) or not 1 <= len(tables) <= MAX_OBJECTS:
                raise SnapshotExportUnavailable("Snapshot manifest table list is invalid.")
            for index, table in enumerate(tables):
                key = f"{parent}/tables/{index}.parquet"
                if not isinstance(table, dict):
                    raise SnapshotExportUnavailable("Snapshot manifest table entry is invalid.")
                size, digest = checked_object(table.get("object"), key)
                archive.writestr(key, read(key, remaining, size, digest))
                actual_bytes += size
        else:
            if type(manifest.get("format_version")) is not int or manifest["format_version"] != 1:
                raise SnapshotExportUnavailable("Snapshot manifest format is invalid.")
            objects = manifest.get("objects")
            if not isinstance(objects, list) or len(objects) != 1:
                raise SnapshotExportUnavailable("Snapshot manifest object list is invalid.")
            size, digest = checked_object(objects[0], "data.parquet")
            key = f"{parent}/data.parquet"
            archive.writestr(key, read(key, remaining, size, digest))
            actual_bytes += size
            schema_key = f"{parent}/schema.json"
            schema_body = read(schema_key, MAX_MANIFEST_BYTES)
            if json_object(schema_body) != manifest.get("schema"):
                raise SnapshotExportUnavailable("Snapshot schema sidecar does not match retained evidence.")
            archive.writestr(schema_key, schema_body)
        if actual_bytes != byte_size:
            raise SnapshotExportUnavailable("Snapshot byte count does not match retained evidence.")
        archive.writestr("metrictrace-backup.json", json.dumps({
            "schema": "metrictrace-local-snapshot-backup/1",
            "workspace_id": str(workspace_id),
            "source_id": str(source_id),
            "dataset_version_id": str(version_id),
            "source_type": source_type,
            "manifest_sha256": content_hash,
            "objects": inventory,
            "scope": "Exact local snapshot objects only; not a database backup or restore operation.",
        }, sort_keys=True, separators=(",", ":")))
    # ZIP_STORED adds only entry headers and the inventory; the strict data
    # cap includes every raw preserved file and limits the allocation.
    return output.getvalue()
