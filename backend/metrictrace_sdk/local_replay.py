"""Isolated, local DuckDB execution used by MetricTrace Lite and Platform."""

from __future__ import annotations

import multiprocessing as mp
import math
import json
import hashlib
import re
import tempfile
from dataclasses import dataclass, asdict, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path
from queue import Empty
from typing import Mapping, Callable

from metrictrace_sdk.core import four_way_attribution, validate_metric_sql, validate_local_numeric_capabilities

_TABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SUPPORTED_SUFFIXES = {".csv", ".parquet"}


@dataclass(frozen=True)
class LocalReplayLimits:
    """Best-effort limits; DuckDB memory limits are not an OS sandbox."""

    timeout_seconds: float = 20
    memory_limit: str = "256MB"
    threads: int = 1
    max_result_bytes: int = 64 * 1024
    max_input_bytes: int = 512 * 1024 * 1024
    max_snapshot_bytes: int = 512 * 1024 * 1024
    csv_decimal_types: Mapping[str, Mapping[str, str]] | None = None
    allow_approximate_csv: bool = False


class LocalReplayError(RuntimeError):
    """A safe, stable error from local replay."""


def validate_limits(limits: LocalReplayLimits) -> None:
    """Reject invalid requested settings rather than silently clamping."""
    if type(limits.threads) is not int or not 1 <= limits.threads <= 32:
        raise LocalReplayError("Thread limit must be an integer from 1 through 32.")
    if type(limits.timeout_seconds) not in {int,float} or not math.isfinite(limits.timeout_seconds) or limits.timeout_seconds <= 0:
        raise LocalReplayError("Timeout must be finite and positive.")
    if any(type(v) is not int or v <= 0 for v in (limits.max_result_bytes, limits.max_input_bytes, limits.max_snapshot_bytes)):
        raise LocalReplayError("Byte limits must be positive integers.")
    if not isinstance(limits.memory_limit,str) or not re.fullmatch(r"[1-9][0-9]*(?:\.[0-9]+)?\s*(?:B|KB|MB|GB|TB|KiB|MiB|GiB|TiB)",limits.memory_limit,flags=re.I):
        raise LocalReplayError("Memory limit must be a positive bounded byte quantity.")
    if type(limits.allow_approximate_csv) is not bool:
        raise LocalReplayError("Approximation policy must be a boolean.")


def _trusted_path(
    value: str, limits: LocalReplayLimits, allowed_roots: tuple[str, ...] = ()
) -> Path:
    try:
        resolved = Path(value).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise LocalReplayError("An authorized dataset file could not be opened.") from exc
    if resolved.suffix.lower() not in _SUPPORTED_SUFFIXES:
        raise LocalReplayError("Only CSV and Parquet inputs are supported.")
    if not resolved.is_file() or resolved.stat().st_size > limits.max_input_bytes:
        raise LocalReplayError("Dataset is unavailable or exceeds the configured input limit.")
    if allowed_roots:
        roots = tuple(Path(root).resolve() for root in allowed_roots)
        if not any(resolved.is_relative_to(root) for root in roots):
            raise LocalReplayError("Dataset path is outside the authorized directories.")
    return resolved


def normalize_datasets(
    datasets: str | Mapping[str, str],
    limits: LocalReplayLimits,
    allowed_roots: tuple[str, ...] = (),
) -> dict[str, Path]:
    """Validate explicitly authorized logical table names and local files."""
    validate_limits(limits)
    items = {"source_data": datasets}.items() if isinstance(datasets, str) else datasets.items()
    normalized: dict[str, Path] = {}
    for name, value in items:
        if not isinstance(name, str) or not _TABLE_NAME.fullmatch(name):
            raise LocalReplayError("Logical table names must be valid SQL identifiers.")
        if name.lower() in {"duckdb_tables", "information_schema", "pg_catalog"}:
            raise LocalReplayError("Reserved logical table name is not allowed.")
        if not isinstance(value, str):
            raise LocalReplayError("Each logical table must name one local file.")
        if name.lower() in normalized:
            raise LocalReplayError("Duplicate case-insensitive logical table name.")
        normalized[name.lower()] = _trusted_path(value, limits, allowed_roots)
    if not normalized:
        raise LocalReplayError("At least one authorized dataset is required.")
    if limits.csv_decimal_types is not None:
        if not isinstance(limits.csv_decimal_types, Mapping) or any(name not in normalized for name in limits.csv_decimal_types):
            raise LocalReplayError("CSV decimal schema names an unknown logical table; table names must match authorized normalized names.")
    return normalized


def _child(
    datasets: dict[str, str],
    sql: str,
    parameters: dict[str, object] | None,
    limits: LocalReplayLimits,
    output,
) -> None:
    try:
        output.put({"ok": True, "value": _execute_scalar(datasets, sql, parameters, limits)})
    except Exception as exc:
        output.put({"ok": False, "error": str(exc)[:512]})


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _sql_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _reader_sql(connection, name: str, source: Path, limits: LocalReplayLimits, *, enforce_policy: bool = True) -> str:
    """Select an exact CSV decimal schema before DuckDB numeric inference."""
    path = _sql_literal(source.as_posix())
    declared = (limits.csv_decimal_types or {}).get(name, {})
    if source.suffix.lower() == ".parquet":
        reader = f"read_parquet({path})"
        if declared:
            native = {row[0]: str(row[1]).replace(" ", "").upper() for row in connection.execute(f"DESCRIBE SELECT * FROM {reader}").fetchall()}
            if not isinstance(declared, Mapping) or any(not isinstance(dtype, str) or native.get(col) != dtype.replace(" ", "").upper() or not re.fullmatch(r"DECIMAL\([0-9]{1,2},[0-9]{1,2}\)", dtype.replace(" ", "").upper()) for col,dtype in declared.items()):
                raise LocalReplayError("Declared decimal schema must match native Parquet column type; no silent cast.")
        return reader
    if not isinstance(declared, Mapping):
        raise LocalReplayError("CSV decimal schema must map column names to DECIMAL(p,s) types.")
    overrides: list[str] = []
    if declared:
        text_reader = f"read_csv_auto({path}, all_varchar=true)"
        columns = {row[0] for row in connection.execute(f"DESCRIBE SELECT * FROM {text_reader}").fetchall()}
        for column, raw_type in declared.items():
            if not isinstance(column, str) or column not in columns or not isinstance(raw_type, str):
                raise LocalReplayError("CSV decimal schema names an unknown column or invalid type.")
            match = re.fullmatch(r"DECIMAL\(\s*(\d{1,2})\s*,\s*(\d{1,2})\s*\)", raw_type.upper())
            if not match:
                raise LocalReplayError("CSV decimal schema only permits DECIMAL(p,s) with explicit precision and scale.")
            precision, scale = map(int, match.groups())
            if not 1 <= precision <= 38 or not 0 <= scale <= precision:
                raise LocalReplayError("CSV DECIMAL precision and scale are out of range.")
            dtype = f"DECIMAL({precision},{scale})"
            ident = _sql_identifier(column)
            fractional = rf"(\.[0-9]{{1,{scale}}})?" if scale else ""
            pattern = rf"[+-]?[0-9]+{fractional}"
            # DuckDB can round conversion beyond scale; check the raw lexeme
            # before a typed read and fail if it would lose information.
            bad = connection.execute(
                f"SELECT COUNT(*) FROM {text_reader} WHERE {ident} IS NOT NULL "
                f"AND (NOT regexp_full_match(trim({ident}), {_sql_literal(pattern)}) "
                f"OR TRY_CAST({ident} AS {dtype}) IS NULL)"
            ).fetchone()[0]
            if bad:
                raise LocalReplayError(f"CSV decimal column {column!r} contains values outside its exact scale/precision.")
            overrides.append(f"{_sql_literal(column)}: {_sql_literal(dtype)}")
    typed_reader = f"read_csv_auto({path}" + (", types={" + ",".join(overrides) + "}" if overrides else "") + ")"
    schema_rows = connection.execute(f"DESCRIBE SELECT * FROM {typed_reader}").fetchall()
    approximate = [row[0] for row in schema_rows if str(row[1]).upper() in {"FLOAT", "REAL", "DOUBLE"}]
    if enforce_policy and approximate and not limits.allow_approximate_csv:
        raise LocalReplayError(
            "CSV inferred approximate numeric columns; declare exact CSV DECIMAL types "
            "or explicitly allow approximate scientific data."
        )
    return typed_reader


def replay_limits_evidence(limits: LocalReplayLimits) -> dict:
    """Serialize the actually enforced limits and numeric schema."""
    result = asdict(limits)
    result["csv_decimal_types"] = result["csv_decimal_types"] or {}
    return result


def validate_replay_parameters(parameters: dict | None, allow_approximate: bool) -> None:
    if parameters is not None and not isinstance(parameters, dict):
        raise LocalReplayError("Replay parameters must be a JSON object.")
    for key, value in (parameters or {}).items():
        if not isinstance(key, str) or type(value) not in {str,int,bool,float,type(None)}:
            raise LocalReplayError("Replay parameters must be named JSON scalar values.")
        if type(value) is float and (not math.isfinite(value) or not allow_approximate):
            raise LocalReplayError("Exact replay rejects approximate floating-point parameters.")
        # DuckDB 1.1.3 binds positive Python integers above UINT64_MAX
        # as DOUBLE, even if a later CAST returns an apparently exact int.
        # Negative integers down to signed HUGEINT_MIN bind natively.
        if type(value) is int and not allow_approximate and not -(2**127) <= value <= 2**64-1:
            raise LocalReplayError("Exact replay rejects integer parameters outside the native DuckDB binding range.")


def _execute_scalar(
    datasets: str | Mapping[str, str], sql: str, parameters: dict[str, object] | None, limits: LocalReplayLimits,
    allowed_roots: tuple[str, ...] = (),
) -> str:
    """Shared DuckDB body; callers choose process isolation appropriate to their host."""
    import duckdb

    paths = normalize_datasets(datasets, limits, allowed_roots)
    try:
        query = validate_metric_sql(sql, allowed_tables=set(paths))
    except ValueError as exc:
        raise LocalReplayError(str(exc)) from exc
    try:
        validate_local_numeric_capabilities(query, limits.allow_approximate_csv)
    except ValueError as exc:
        raise LocalReplayError(str(exc)) from exc
    validate_replay_parameters(parameters, limits.allow_approximate_csv)
    connection = duckdb.connect(":memory:")
    try:
        connection.execute("SET autoinstall_known_extensions = false")
        connection.execute("SET autoload_known_extensions = false")
        connection.execute("SET TimeZone = 'UTC'")
        connection.execute("SET memory_limit = ?", [limits.memory_limit])
        connection.execute(f"SET threads = {limits.threads}")
        for name, source in paths.items():
            reader = _reader_sql(connection, name, source, limits)
            connection.execute(f"CREATE VIEW {_sql_identifier(name)} AS SELECT * FROM {reader}")
            schema = connection.execute(f"DESCRIBE SELECT * FROM {_sql_identifier(name)}").fetchall()
            if not limits.allow_approximate_csv and any(re.search(r"\b(FLOAT|REAL|DOUBLE|UHUGEINT)\b", str(column[1]).upper()) for column in schema):
                raise LocalReplayError("Exact replay rejects potentially approximate numeric source columns, including mixed-sign UHUGEINT; use supported exact DECIMAL or integer data.")
        # DuckDB native relation types distinguish DOUBLE, VARCHAR and DECIMAL,
        # unlike DB-API description which labels all numeric values NUMBER.
        relation = connection.sql(query, params=parameters or {})
        result_types = relation.types
        rows = relation.fetchmany(2)
        if len(rows) != 1 or len(rows[0]) != 1 or rows[0][0] is None:
            raise LocalReplayError("Metric SQL must return exactly one non-null scalar.")
        raw = rows[0][0]
        native_type = str(result_types[0]).upper()
        if isinstance(raw, float):
            if not math.isfinite(raw):
                raise LocalReplayError("Metric SQL returned a non-finite numeric value.")
            if not limits.allow_approximate_csv:
                raise LocalReplayError("Exact replay rejects approximate numeric SQL results (" + native_type + ").")
        elif type(raw) is not int and not isinstance(raw, Decimal):
            raise LocalReplayError("Metric SQL must return a native numeric scalar, not " + native_type + ".")
        value = Decimal(str(raw))
        if not value.is_finite():
            raise LocalReplayError("Metric SQL returned a non-finite numeric value.")
        serialized = str(value)
        if len(serialized.encode("utf-8")) > limits.max_result_bytes:
            raise LocalReplayError("Metric result exceeds the configured output limit.")
        return serialized
    finally:
        connection.close()


def execute_local_scalar(
    datasets: str | Mapping[str, str],
    sql: str,
    limits: LocalReplayLimits = LocalReplayLimits(),
    parameters: dict[str, object] | None = None,
    allowed_roots: tuple[str, ...] = (),
) -> Decimal:
    paths = normalize_datasets(datasets, limits, allowed_roots)
    try:
        validate_metric_sql(sql, allowed_tables=set(paths))
    except ValueError as exc:
        raise LocalReplayError(str(exc)) from exc
    context = mp.get_context("spawn")
    output = context.Queue(maxsize=1)
    process = context.Process(
        target=_child,
        args=({name: str(path) for name, path in paths.items()}, sql, parameters, limits, output),
    )
    process.start()
    process.join(limits.timeout_seconds)
    if process.is_alive():
        process.terminate()
        process.join(5)
        raise LocalReplayError("Metric execution exceeded its wall-clock limit and was terminated.")
    try:
        message = output.get_nowait()
    except Empty as exc:
        raise LocalReplayError("Metric execution ended without a result.") from exc
    if not message["ok"]:
        raise LocalReplayError(message["error"])
    try:
        return Decimal(message["value"])
    except InvalidOperation as exc:
        raise LocalReplayError("Metric SQL did not return a decimal-compatible scalar.") from exc


def _replay_with_pinned_inputs(
    execute: Callable, old_datasets, new_datasets, old_sql, new_sql,
    limits, parameters, allowed_roots,
) -> dict:
    """Use one private bounded copy per source for all four replay cells."""
    validate_limits(limits)
    validate_replay_parameters(parameters, limits.allow_approximate_csv)
    # Freeze canonical parameters before execution and bind that exact value
    # to the result. Do not accept nonfinite/non-JSON parameter evidence.
    try:
        param_bytes = json.dumps(parameters or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        parameters = json.loads(param_bytes)
    except (TypeError, ValueError) as exc:
        raise LocalReplayError("Replay parameters must be finite JSON values.") from exc
    validate_replay_parameters(parameters, limits.allow_approximate_csv)
    # Freeze schema/limits too, since a frozen dataclass's mapping may mutate.
    limits = replace(limits, csv_decimal_types=json.loads(json.dumps(limits.csv_decimal_types or {}, allow_nan=False)))
    bound_limits = replay_limits_evidence(limits)
    definition_binding = {"old_sql_sha256": hashlib.sha256(old_sql.encode()).hexdigest(), "new_sql_sha256": hashlib.sha256(new_sql.encode()).hexdigest(), "parameters": parameters}
    old = normalize_datasets(old_datasets, limits, allowed_roots)
    new = normalize_datasets(new_datasets, limits, allowed_roots)
    with tempfile.TemporaryDirectory(prefix="metrictrace-localsnapshot-") as directory:
        root = Path(directory)
        copied: dict[Path, tuple[str, dict[str, object]]] = {}
        total_bytes = 0

        def pin(paths: Mapping[str, Path]):
            nonlocal total_bytes
            pinned: dict[str, str] = {}
            identities: dict[str, dict[str, object]] = {}
            for name, path in sorted(paths.items()):
                if path not in copied:
                    destination = root / f"snapshot-{len(copied)}{path.suffix.lower()}"
                    digest, count = hashlib.sha256(), 0
                    try:
                        # Resolve before open, compare fstat/mtime before and
                        # after streaming copy, and check the authorized source
                        # identity against this exact copied payload at report time.
                        with path.open("rb") as source, destination.open("xb") as target:
                            import os
                            before = os.fstat(source.fileno())
                            for block in iter(lambda: source.read(1024 * 1024), b""):
                                count += len(block)
                                if count > limits.max_input_bytes or total_bytes + count > limits.max_snapshot_bytes:
                                    raise LocalReplayError("Replay inputs exceed the aggregate snapshot copy limit.")
                                digest.update(block)
                                target.write(block)
                            after = os.fstat(source.fileno())
                            if before.st_size != count or after.st_size != count or before.st_mtime_ns != after.st_mtime_ns or before.st_ctime_ns != after.st_ctime_ns:
                                raise LocalReplayError("An input changed during the snapshot copy; retry using stable historical files.")
                    except OSError as exc:
                        raise LocalReplayError("Replay could not pin the authorized file.") from exc
                    total_bytes += count
                    copied[path] = (str(destination), {"file_name": path.name, "sha256": digest.hexdigest(), "size_bytes": count})
                pinned[name], identities[name] = copied[path]
            return pinned, identities

        pinned_old, old_identity = pin(old)
        pinned_new, new_identity = pin(new)
        staged_roots = (directory,)
        # Schema evidence is read only from the same immutable copies used
        # for execution, never from a subsequently edited original file.
        schema_evidence = {"old": inspect_datasets(pinned_old, limits, allowed_roots=staged_roots), "new": inspect_datasets(pinned_new, limits, allowed_roots=staged_roots)}
        a = execute(pinned_old, old_sql, limits, parameters, staged_roots)
        b = execute(pinned_old, new_sql, limits, parameters, staged_roots)
        c = execute(pinned_new, old_sql, limits, parameters, staged_roots)
        d = execute(pinned_new, new_sql, limits, parameters, staged_roots)
        return {
            "cells": {
                "old_data_old_definition": str(a), "old_data_new_definition": str(b),
                "new_data_old_definition": str(c), "new_data_new_definition": str(d),
            },
            "attribution": four_way_attribution(a, b, c, d),
            "pinned_input_evidence": {"old_datasets": old_identity, "new_datasets": new_identity},
            "numeric_mode": "approximate_permitted" if limits.allow_approximate_csv else "bounded_exact_numeric",
            "definition_binding": definition_binding,
            "execution_limits": bound_limits,
            "schema_evidence": schema_evidence,
            "pinned_snapshot_bytes": total_bytes,
        }


def run_local_four_way(
    old_datasets: str | Mapping[str, str], new_datasets: str | Mapping[str, str],
    old_sql: str, new_sql: str, limits: LocalReplayLimits = LocalReplayLimits(),
    parameters: dict[str, object] | None = None, allowed_roots: tuple[str, ...] = (),
) -> dict:
    """Run four actual cells on pinned local bytes; never interpret failures as zero."""
    return _replay_with_pinned_inputs(
        execute_local_scalar, old_datasets, new_datasets, old_sql, new_sql,
        limits, parameters, allowed_roots,
    )


def run_local_four_way_in_process(
    old_datasets: str | Mapping[str, str], new_datasets: str | Mapping[str, str], old_sql: str, new_sql: str,
    limits: LocalReplayLimits = LocalReplayLimits(), parameters: dict[str, object] | None = None,
    allowed_roots: tuple[str, ...] = (),
) -> dict:
    """Shared calculation for a clean worker subprocess, with pinned local bytes."""
    return _replay_with_pinned_inputs(
        execute_local_scalar_in_process, old_datasets, new_datasets, old_sql, new_sql,
        limits, parameters, allowed_roots,
    )


def execute_local_scalar_in_process(
    datasets: str | Mapping[str, str],
    sql: str,
    limits: LocalReplayLimits = LocalReplayLimits(),
    parameters: dict[str, object] | None = None,
    allowed_roots: tuple[str, ...] = (),
) -> Decimal:
    """Execute one authorized scalar in a dedicated worker-owned process."""
    try:
        return Decimal(_execute_scalar(datasets, sql, parameters, limits, allowed_roots))
    except InvalidOperation as exc:
        raise LocalReplayError("Metric SQL did not return a decimal-compatible scalar.") from exc


def inspect_datasets(
    datasets: str | Mapping[str, str],
    limits: LocalReplayLimits = LocalReplayLimits(),
    allowed_roots: tuple[str, ...] = (),
) -> dict[str, dict[str, object]]:
    """Return no-record schema metadata for explicitly authorized dataset files."""
    import duckdb

    paths = normalize_datasets(datasets, limits, allowed_roots)
    connection = duckdb.connect(":memory:")
    try:
        result: dict[str, dict[str, object]] = {}
        for name, source in paths.items():
            reader = _reader_sql(connection, name, source, limits, enforce_policy=False)
            columns = connection.execute(f"DESCRIBE SELECT * FROM {reader}").fetchall()
            result[name] = {
                "columns": [{"name": row[0], "type": str(row[1]).upper()} for row in columns],
                "format": source.suffix.lower().lstrip("."),
                "size_bytes": source.stat().st_size,
            }
        return result
    finally:
        connection.close()


def compare_dataset_schemas(old: Mapping[str, dict], new: Mapping[str, dict]) -> dict[str, object]:
    """Strictly compare names and types; never guess renames."""
    diagnostics: list[dict[str, object]] = []
    for name in sorted(set(old) | set(new)):
        if name not in old:
            diagnostics.append({"table": name, "kind": "added_table"})
            continue
        if name not in new:
            diagnostics.append({"table": name, "kind": "missing_table"})
            continue
        old_columns = {column["name"]: column["type"] for column in old[name]["columns"]}
        new_columns = {column["name"]: column["type"] for column in new[name]["columns"]}
        for column in sorted(set(old_columns) - set(new_columns)):
            diagnostics.append({"table": name, "column": column, "kind": "removed_column"})
        for column in sorted(set(new_columns) - set(old_columns)):
            diagnostics.append({"table": name, "column": column, "kind": "added_column"})
        for column in sorted(set(old_columns) & set(new_columns)):
            if old_columns[column] != new_columns[column]:
                diagnostics.append(
                    {
                        "table": name,
                        "column": column,
                        "kind": "type_change",
                        "old": old_columns[column],
                        "new": new_columns[column],
                    }
                )
    return {
        "compatible": not diagnostics,
        "diagnostics": diagnostics,
        "rename_detection": "disabled_without_explicit_mapping",
    }
