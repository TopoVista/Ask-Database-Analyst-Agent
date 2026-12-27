"""Dataset service: persistence + lifecycle for ingested datasets."""

from __future__ import annotations

import anyio
import hashlib
import json
import os
import tempfile
from threading import Event
import math
import sqlite3
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.config import get_settings
from app.data.descriptor import DatasetDescriptor
from app.data.ingestion import IngestionError, MAX_ROWS, ingest_bytes
from app.data.profiler_deep import deep_profile
from app.models.dataset import Dataset, DatasetArtifact, DatasetArtifactGuard


_ANALYSIS_RESULT_LIMIT = 100
_ANALYSIS_FILE_LIMIT_BYTES = 64 * 1024 * 1024
_ANALYSIS_GROUP_LABEL_LIMIT = 512
_ANALYSIS_SCAN_SECONDS = 5.0
_ARTIFACT_MAX_BYTES = 1024 * 1024
_ARTIFACT_OWNER_QUOTA_BYTES = 8 * 1024 * 1024
_ARTIFACT_GLOBAL_QUOTA_BYTES = 32 * 1024 * 1024
# A conservative local-DB footprint guard, not a claim about provider quota.
_ARTIFACT_POSTGRES_DB_CAP_BYTES = 256 * 1024 * 1024
_ARTIFACT_PG_GROWTH_MULTIPLIER = 4
_DATASET_WORKERS = anyio.CapacityLimiter(2)
_DATASET_READS = anyio.CapacityLimiter(2)


def _read_capped(path: Path, limit: int) -> bytes:
    """Read a regular cache file without following symlinks or allocating unbounded bytes."""
    if path.is_symlink() or not path.is_file():
        raise IngestionError("Dataset cache file is unavailable.")
    with path.open("rb") as handle:
        content = handle.read(limit + 1)
    if len(content) > limit:
        raise IngestionError("Normalized dataset exceeds the 1 MiB durable upload limit. Split into smaller files.")
    return content


def _valid_bytes(content: bytes, size: int, digest: str) -> bool:
    return 0 < size <= _ARTIFACT_MAX_BYTES and len(content) == size and hashlib.sha256(content).hexdigest() == digest


def _prepare_durable_upload(filename: str, content: bytes, dataset_id: str):
    """The worker owns its private temp directory, including cancellation."""
    with tempfile.TemporaryDirectory(prefix="metric-dataset-ingest-") as root:
        descriptor, path, _rows = ingest_bytes(filename, content, dataset_id=dataset_id, uploads_dir=Path(root))
        artifact = _read_capped(path, _ARTIFACT_MAX_BYTES)
        if not artifact:
            raise IngestionError("Normalized dataset is empty.")
        return descriptor, artifact


def _prepare_legacy_upload(filename: str, content: bytes, dataset_id: str, target: Path, cancelled: Event):
    """Publish only a unique legacy upload; worker cleans late cancellation."""
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix=".dataset-ingest-", dir=target.parent) as root:
            descriptor, path, rows = ingest_bytes(filename, content, dataset_id=dataset_id, uploads_dir=Path(root))
            if cancelled.is_set():
                raise IngestionError("Upload cancelled.")
            os.replace(path, target)
            return descriptor, target, rows
    finally:
        if cancelled.is_set():
            target.unlink(missing_ok=True)


def _private_operation(payload: bytes, operation):
    """Never publish restored bytes to a reusable or owner-shared cache path."""
    with tempfile.TemporaryDirectory(prefix="metric-dataset-read-") as root:
        path = Path(root) / "verified.db"
        path.write_bytes(payload)
        # Permission is defense in depth; SQLite's URI mode is independently read-only.
        path.chmod(0o400)
        return operation(path)


def _readonly_table(path: Path, table: str, limit: int | None = None) -> list[dict]:
    deadline = time.monotonic() + _ANALYSIS_SCAN_SECONDS
    conn = None
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        cap = min(limit, MAX_ROWS) if limit is not None else MAX_ROWS + 1
        cursor = conn.execute(f"SELECT * FROM {_quote_identifier(table)} LIMIT ?", (cap,))
        rows = []
        for row in cursor:
            if time.monotonic() > deadline or len(rows) == MAX_ROWS:
                raise IngestionError("Dataset read exceeded its supported limits.")
            rows.append(dict(row))
        return rows
    except sqlite3.Error as exc:
        raise IngestionError("Dataset could not be read safely.") from exc
    finally:
        if conn is not None:
            conn.close()


@dataclass(frozen=True)
class DatasetAnalysisInput:
    """Loaded scalar metadata copied before leaving the async DB session."""
    id: str
    name: str
    file_path: str
    row_count: int
    descriptor_json: str

    @classmethod
    def from_dataset(cls, dataset: Dataset, path: Path) -> "DatasetAnalysisInput":
        return cls(dataset.id, dataset.name, str(path), dataset.row_count, dataset.descriptor_json)


def _quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _read_analysis_rows(dataset: DatasetAnalysisInput, table: str, columns: list[str]):
    """Read only requested registered columns using a bounded, read-only scan."""
    path = Path(dataset.file_path).resolve()
    try:
        if not path.is_file() or path.stat().st_size > _ANALYSIS_FILE_LIMIT_BYTES:
            raise IngestionError("Dataset file is unavailable or exceeds the analysis size limit.")
    except OSError as exc:
        raise IngestionError("Dataset file is unavailable.") from exc
    deadline = time.monotonic() + _ANALYSIS_SCAN_SECONDS
    conn = None
    try:
        conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        selected = ", ".join(_quote_identifier(column) for column in columns)
        cursor = conn.execute(f'SELECT {selected} FROM {_quote_identifier(table)} LIMIT ?', (MAX_ROWS + 1,))
        for row in cursor:
            if time.monotonic() > deadline:
                raise IngestionError("Dataset analysis time limit reached; use a smaller dataset.")
            yield row
    except sqlite3.Error as exc:
        raise IngestionError("Dataset scan failed or exceeded its time limit; re-upload or use a smaller dataset.") from exc
    finally:
        if conn is not None:
            conn.close()


class DatasetService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.settings = get_settings()

    @property
    def uploads_dir(self) -> Path:
        return Path(self.settings.uploads_dir).resolve()

    async def list_datasets(self, user_id: str) -> list[Dataset]:
        await self._bound_postgres_waits()
        result = await self.db.execute(
            select(Dataset).where(Dataset.user_id == user_id).order_by(Dataset.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_dataset(self, dataset_id: str, user_id: str) -> Dataset | None:
        await self._bound_postgres_waits()
        result = await self.db.execute(
            select(Dataset).where(Dataset.id == dataset_id, Dataset.user_id == user_id)
        )
        return result.scalars().first()

    async def _bound_postgres_waits(self) -> None:
        if self.db.get_bind().dialect.name == "postgresql":
            await self.db.execute(text("SET LOCAL lock_timeout = '2000ms'"))
            await self.db.execute(text("SET LOCAL statement_timeout = '5000ms'"))

    async def _lock_artifact_quota(self) -> None:
        """Acquire one transaction-scoped write lock across both quota checks.

        PostgreSQL serializes UPDATE on the singleton; SQLite uses its write
        transaction. The migration seeds the row; create_all test databases
        can initialize it atomically with the same insert-on-conflict behavior.
        """
        dialect = self.db.get_bind().dialect.name
        insert = pg_insert if dialect == "postgresql" else sqlite_insert if dialect == "sqlite" else None
        if insert is None:
            raise IngestionError("Durable uploads require PostgreSQL or SQLite.")
        await self._bound_postgres_waits()
        await self.db.execute(insert(DatasetArtifactGuard).values(id=1).on_conflict_do_nothing(index_elements=["id"]))
        await self.db.execute(update(DatasetArtifactGuard).where(DatasetArtifactGuard.id == 1).values(id=1))

    async def _check_postgres_capacity(self, size: int) -> None:
        if self.db.get_bind().dialect.name != "postgresql":
            return
        try:
            database_size = (await self.db.execute(text("SELECT pg_database_size(current_database())"))).scalar_one()
        except Exception as exc:
            raise IngestionError("Database storage headroom could not be verified; durable upload refused.") from exc
        if type(database_size) is not int or database_size < 0 or (
            database_size + size * _ARTIFACT_PG_GROWTH_MULTIPLIER > _ARTIFACT_POSTGRES_DB_CAP_BYTES
        ):
            raise IngestionError("Database storage headroom is insufficient; durable upload refused.")

    async def _reserve_artifact(self, user_id: str, size: int) -> None:
        await self._lock_artifact_quota()
        await self._check_postgres_capacity(size)
        total = (await self.db.execute(select(func.coalesce(func.sum(DatasetArtifact.size_bytes), 0)))).scalar_one()
        owned = (await self.db.execute(
            select(func.coalesce(func.sum(DatasetArtifact.size_bytes), 0))
            .join(Dataset, Dataset.id == DatasetArtifact.dataset_id).where(Dataset.user_id == user_id)
        )).scalar_one()
        if total + size > _ARTIFACT_GLOBAL_QUOTA_BYTES or owned + size > _ARTIFACT_OWNER_QUOTA_BYTES:
            raise IngestionError("Durable dataset storage quota reached. Delete unused datasets before uploading more.")

    def _cache_path(self, dataset_id: str) -> Path:
        try:
            valid = len(dataset_id) == 32 and uuid.UUID(dataset_id).hex == dataset_id
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise IngestionError("Dataset cache identity is invalid.")
        return self.uploads_dir / f"{dataset_id}.db"

    async def _verified_payload(self, dataset: Dataset) -> bytes:
        await self._bound_postgres_waits()
        # One owner-scoped statement is the authority on every durable read.
        artifact = (await self.db.execute(
            select(DatasetArtifact.size_bytes, DatasetArtifact.sha256, DatasetArtifact.payload)
            .join(Dataset, Dataset.id == DatasetArtifact.dataset_id)
            .where(Dataset.id == dataset.id, Dataset.user_id == dataset.user_id, Dataset.database_backed.is_(True))
        )).one_or_none()
        if artifact is None:
            raise IngestionError("The durable dataset artifact is missing. Please re-upload it.")
        size, digest, payload = artifact
        if payload is None or not _valid_bytes(payload, size, digest):
            raise IngestionError("The durable dataset failed its integrity check. Please re-upload it.")
        return payload

    def _legacy_path(self, dataset: Dataset) -> Path:
        path = Path(dataset.file_path)
        self._require_file(dataset)
        if path.is_symlink() or path.resolve().parent != self.uploads_dir:
            raise IngestionError("Legacy dataset cache is outside the upload directory. Please re-upload it.")
        return path

    async def _read_operation(self, dataset: Dataset, operation):
        """Read admitted snapshot; worker owns cleanup even after caller cancellation."""
        async with _DATASET_READS:
            if dataset.database_backed:
                payload = await self._verified_payload(dataset)
                return await anyio.to_thread.run_sync(
                    partial(_private_operation, payload, operation),
                    abandon_on_cancel=False, limiter=_DATASET_WORKERS,
                )
            path = self._legacy_path(dataset)
            return await anyio.to_thread.run_sync(
                partial(operation, path), abandon_on_cancel=False, limiter=_DATASET_WORKERS,
            )

    async def analyze_dataset(self, dataset: Dataset, *, operation: str, group_by: str | None, measure: str | None):
        inputs = DatasetAnalysisInput.from_dataset(dataset, Path(dataset.file_path))
        def run(path: Path):
            return self.analyze_table(replace(inputs, file_path=str(path)), operation=operation,
                                      group_by=group_by, measure=measure)
        return await self._read_operation(dataset, run)

    async def ingest_upload(self, user_id: str, filename: str, content: bytes) -> Dataset:
        if len(content) > self.settings.max_upload_bytes:
            raise IngestionError(
                f"file is {len(content)} bytes; upload limit is {self.settings.max_upload_bytes}"
            )
        dataset_id = uuid.uuid4().hex
        db_path = self._cache_path(dataset_id)
        durable = self.settings.dataset_database_artifacts_enabled
        commit_started = False
        cancelled = Event()
        try:
            artifact = None
            if durable:
                descriptor, artifact = await anyio.to_thread.run_sync(
                    partial(_prepare_durable_upload, filename, content, dataset_id),
                    abandon_on_cancel=False, limiter=_DATASET_WORKERS,
                )
                await self._reserve_artifact(user_id, len(artifact))
            else:
                descriptor, db_path, _df = await anyio.to_thread.run_sync(
                    partial(_prepare_legacy_upload, filename, content, dataset_id, db_path, cancelled),
                    abandon_on_cancel=False, limiter=_DATASET_WORKERS,
                )
            await self._bound_postgres_waits()
            dataset = Dataset(
                id=dataset_id,
                user_id=user_id,
                name=descriptor.name,
                filename=filename,
                source_type=descriptor.source.removeprefix("file:"),
                file_path=str(db_path),
                row_count=descriptor.row_count,
                column_count=descriptor.column_count,
                descriptor_json=json.dumps(descriptor.to_dict()),
                database_backed=artifact is not None,
            )
            self.db.add(dataset)
            await self.db.flush()
            if artifact is not None:
                self.db.add(DatasetArtifact(dataset_id=dataset_id, size_bytes=len(artifact),
                                            sha256=hashlib.sha256(artifact).hexdigest(), payload=artifact))
            commit_started = True
            await self.db.commit()
        except BaseException:
            if not durable and not commit_started:
                cancelled.set()
            # An ambiguous commit may have succeeded: never remove committed
            # metadata/payload or the only legacy file solely on timeout.
            try:
                await self.db.rollback()
            finally:
                if not durable and not commit_started:
                    db_path.unlink(missing_ok=True)
            raise
        await self.db.refresh(dataset)
        return dataset

    async def run_deep_profile(self, dataset: Dataset) -> Dataset:
        descriptor = self._descriptor(dataset)
        columns = [c.name for c in descriptor.columns]
        table = descriptor.table_name or "data"
        def run(path: Path):
            return deep_profile(columns, _readonly_table(path, table), descriptor)
        updated = await self._read_operation(dataset, run)
        dataset.row_count = updated.row_count
        dataset.column_count = updated.column_count
        dataset.descriptor_json = json.dumps(updated.to_dict())
        try:
            await self.db.commit()
        except StaleDataError as exc:
            await self.db.rollback()
            raise IngestionError("Dataset was deleted during profiling.") from exc
        await self.db.refresh(dataset)
        return dataset

    async def preview_table(self, dataset: Dataset, limit: int = 20) -> dict[str, Any]:
        descriptor = self._descriptor(dataset)
        table = descriptor.table_name or "data"
        rows = await self._read_operation(dataset, partial(_readonly_table, table=table, limit=limit))
        columns = list(rows[0].keys()) if rows else [c.name for c in descriptor.columns]
        return {
            "dataset_id": dataset.id,
            "table_name": table,
            "columns": columns,
            "rows_preview": rows[:limit],
        }

    def analyze_table(
        self, dataset: DatasetAnalysisInput, *, operation: str, group_by: str | None = None, measure: str | None = None
    ) -> dict[str, Any]:
        """Execute one bounded, allow-listed analysis over a registered file.

        Keeping this in Python rather than accepting generated SQL makes the
        supported surface auditable: schema summary, grouped row count, or
        grouped numeric sum.  Results are capped to protect the free tier.
        """
        descriptor = self._descriptor(dataset)
        self._require_file(dataset)
        known = {column.name for column in descriptor.columns}
        if operation not in {"schema_summary", "group_count", "group_sum"}:
            raise IngestionError("Choose schema_summary, group_count, or group_sum.")
        if operation == "schema_summary":
            rows = [
                {
                    "column": column.name,
                    "type": column.dtype,
                    "semantic_type": column.semantic_type,
                    "missing_count": column.missing_count,
                    "unique_count": column.unique_count,
                }
                for column in descriptor.columns[:_ANALYSIS_RESULT_LIMIT]
            ]
            return {
                "dataset_id": dataset.id,
                "dataset_name": dataset.name,
                "operation": operation,
                "columns": ["column", "type", "semantic_type", "missing_count", "unique_count"],
                "rows": rows,
                "row_count": len(rows),
                "evidence": {"source": "registered_dataset_descriptor", "input_rows": dataset.row_count, "rows_scanned": 0,
                             "result_limit": _ANALYSIS_RESULT_LIMIT, "columns_total": len(descriptor.columns),
                             "results_truncated": len(descriptor.columns) > _ANALYSIS_RESULT_LIMIT},
            }

        if not group_by or group_by not in known:
            raise IngestionError("Choose a group-by column from this dataset's schema.")
        if operation == "group_sum" and (not measure or measure not in known):
            raise IngestionError("Choose a numeric measure column from this dataset's schema.")

        if not 0 <= dataset.row_count <= MAX_ROWS:
            raise IngestionError(f"Analysis supports at most {MAX_ROWS} input rows; use a smaller dataset.")

        # Keep NULL missing groups distinct from a literal "(missing)" label.
        counts: dict[str | None, int] = defaultdict(int)
        sums: dict[str | None, list[float]] = defaultdict(list)
        invalid_values = 0
        input_rows = 0
        selected = [group_by] if operation == "group_count" else [group_by, measure]
        scan = _read_analysis_rows(dataset, descriptor.table_name or "data", selected)
        try:
            for row in scan:
                input_rows += 1
                if input_rows > MAX_ROWS:
                    raise IngestionError(f"Analysis supports at most {MAX_ROWS} input rows; no partial result was returned.")
                key = None if row[0] in (None, "") else str(row[0])
                if key is not None and len(key) > _ANALYSIS_GROUP_LABEL_LIMIT:
                    raise IngestionError("Group labels exceed the 512-character analysis limit; use a smaller categorical field.")
                if operation == "group_count":
                    counts[key] += 1
                else:
                    try:
                        value = float(row[1])
                    except (TypeError, ValueError, OverflowError):
                        invalid_values += 1
                        continue
                    if not math.isfinite(value):
                        invalid_values += 1
                        continue
                    sums[key].append(value)
        finally:
            scan.close()
        if input_rows != dataset.row_count:
            raise IngestionError("Dataset rows do not match the registered metadata; please re-upload the dataset.")

        if operation == "group_count":
            aggregates = counts
        else:
            try:
                aggregates = {key: math.fsum(values) for key, values in sums.items()}
            except OverflowError as exc:
                raise IngestionError("A grouped sum exceeds the supported numeric range.") from exc
            if any(not math.isfinite(value) for value in aggregates.values()):
                raise IngestionError("A grouped sum exceeds the supported numeric range.")
        value_column = "row_count" if operation == "group_count" else f"sum_{measure}"
        if value_column == group_by:
            value_column += "_value"
        result_rows = [
            {group_by: key, value_column: value}
            for key, value in sorted(aggregates.items(), key=lambda item: (-item[1], item[0] is None, item[0] or ""))[:_ANALYSIS_RESULT_LIMIT]
        ]
        return {
            "dataset_id": dataset.id,
            "dataset_name": dataset.name,
            "operation": operation,
            "columns": [group_by, value_column],
            "rows": result_rows,
            "row_count": len(result_rows),
            "evidence": {
                "source": "registered_dataset",
                "input_rows": input_rows,
                "input_limit": MAX_ROWS,
                "groups_total": len(aggregates),
                "groups_returned": len(result_rows),
                "results_truncated": len(aggregates) > _ANALYSIS_RESULT_LIMIT,
                "result_limit": _ANALYSIS_RESULT_LIMIT,
                "excluded_non_numeric_or_missing_measure_values": invalid_values,
            },
        }

    def connection_string(self, dataset: Dataset) -> str:
        """Legacy compatibility only; durable artifacts require scoped operations."""
        if dataset.database_backed:
            raise IngestionError("Use a verified scoped operation for durable datasets.")
        path = self._legacy_path(dataset)
        return f"sqlite+aiosqlite:///{path.resolve().as_posix()}"

    async def delete_dataset(self, dataset: Dataset) -> None:
        await self._lock_artifact_quota()
        await self.db.execute(delete(DatasetArtifact).where(DatasetArtifact.dataset_id == dataset.id))
        await self.db.delete(dataset)
        await self.db.commit()
        # Cache cleanup follows durable deletion; it is not an authority.
        try:
            path = self._cache_path(dataset.id) if dataset.database_backed else Path(dataset.file_path)
            if path.parent.resolve() == self.uploads_dir:
                path.unlink(missing_ok=True)
        except (OSError, IngestionError, ValueError):
            pass

    def _descriptor(self, dataset: Dataset) -> DatasetDescriptor:
        data = json.loads(dataset.descriptor_json)
        return DatasetDescriptor.from_dict(data)

    @staticmethod
    def _require_file(dataset: Dataset) -> None:
        if not Path(dataset.file_path).is_file():
            raise IngestionError("Dataset working file is unavailable after a service restart. Please re-upload it.")
