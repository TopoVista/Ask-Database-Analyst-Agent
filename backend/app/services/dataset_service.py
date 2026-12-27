"""Dataset service: persistence + lifecycle for ingested datasets."""

from __future__ import annotations

import asyncio
import json
import math
import sqlite3
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.data.descriptor import DatasetDescriptor
from app.data.ingestion import IngestionError, MAX_ROWS, ingest_bytes, read_table
from app.data.profiler_deep import deep_profile
from app.models.dataset import Dataset


_ANALYSIS_RESULT_LIMIT = 100
_ANALYSIS_FILE_LIMIT_BYTES = 64 * 1024 * 1024
_ANALYSIS_GROUP_LABEL_LIMIT = 512
_ANALYSIS_SCAN_SECONDS = 5.0


@dataclass(frozen=True)
class DatasetAnalysisInput:
    """Loaded scalar metadata copied before leaving the async DB session."""
    id: str
    name: str
    file_path: str
    row_count: int
    descriptor_json: str

    @classmethod
    def from_dataset(cls, dataset: Dataset) -> "DatasetAnalysisInput":
        return cls(dataset.id, dataset.name, dataset.file_path, dataset.row_count, dataset.descriptor_json)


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
        result = await self.db.execute(
            select(Dataset).where(Dataset.user_id == user_id).order_by(Dataset.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_dataset(self, dataset_id: str, user_id: str) -> Dataset | None:
        result = await self.db.execute(
            select(Dataset).where(Dataset.id == dataset_id, Dataset.user_id == user_id)
        )
        return result.scalars().first()

    async def ingest_upload(self, user_id: str, filename: str, content: bytes) -> Dataset:
        if len(content) > self.settings.max_upload_bytes:
            raise IngestionError(
                f"file is {len(content)} bytes; upload limit is {self.settings.max_upload_bytes}"
            )
        dataset_id = uuid.uuid4().hex
        descriptor, db_path, _df = await asyncio.to_thread(
            ingest_bytes, filename, content, dataset_id=dataset_id, uploads_dir=self.uploads_dir
        )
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
        )
        self.db.add(dataset)
        await self.db.commit()
        await self.db.refresh(dataset)
        return dataset

    async def run_deep_profile(self, dataset: Dataset) -> Dataset:
        """Run the deep profiler on an ingested dataset and persist the result."""
        descriptor = self._descriptor(dataset)
        self._require_file(dataset)
        rows = await asyncio.to_thread(read_table, Path(dataset.file_path), descriptor.table_name or "data")
        columns = [c.name for c in descriptor.columns]
        updated = await asyncio.to_thread(deep_profile, columns, rows, descriptor)
        dataset.row_count = updated.row_count
        dataset.column_count = updated.column_count
        dataset.descriptor_json = json.dumps(updated.to_dict())
        await self.db.commit()
        await self.db.refresh(dataset)
        return dataset

    def preview_table(self, dataset: Dataset, limit: int = 20) -> dict[str, Any]:
        descriptor = self._descriptor(dataset)
        self._require_file(dataset)
        rows = read_table(Path(dataset.file_path), descriptor.table_name or "data", limit=limit)
        columns = list(rows[0].keys()) if rows else [c.name for c in descriptor.columns]
        # Keep this response aligned with TablePreviewResponse.  The former
        # ``rows`` key caused a production-only response-validation 500.
        return {
            "dataset_id": dataset.id,
            "table_name": descriptor.table_name or "data",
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
        """SQLite async connection string so the SQL agent can analyze this dataset."""
        path = Path(dataset.file_path).resolve().as_posix()
        return f"sqlite+aiosqlite:///{path}"

    def delete_dataset(self, dataset: Dataset) -> None:
        path = Path(dataset.file_path)
        if path.exists():
            path.unlink(missing_ok=True)

    def _descriptor(self, dataset: Dataset) -> DatasetDescriptor:
        data = json.loads(dataset.descriptor_json)
        return DatasetDescriptor.from_dict(data)

    @staticmethod
    def _require_file(dataset: Dataset) -> None:
        if not Path(dataset.file_path).is_file():
            raise IngestionError("Dataset working file is unavailable after a service restart. Please re-upload it.")
