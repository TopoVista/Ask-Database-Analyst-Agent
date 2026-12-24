"""Canonical, shareable local replay reports; reports are integrity checked, not signed."""

from __future__ import annotations

import hashlib
import json
import re
import math
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Mapping

from metrictrace_sdk import __version__
from metrictrace_sdk.core import four_way_attribution
from metrictrace_sdk.local_replay import (
    LocalReplayError,
    LocalReplayLimits,
    compare_dataset_schemas,
    inspect_datasets,
    normalize_datasets,
    run_local_four_way,
    replay_limits_evidence,
    validate_replay_parameters,
    validate_limits,
)

REPORT_SCHEMA_VERSION = "1.1"
DECISION_RECEIPT_SCHEMA_VERSION = "1.0"


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _same_json(left: object, right: object) -> bool:
    """JSON comparison that preserves bool/int/float distinctions and types."""
    try:
        return _canonical(left) == _canonical(right)
    except (TypeError, ValueError, OverflowError):
        return False


_CELL_KEYS = (
    "old_data_old_definition",
    "old_data_new_definition",
    "new_data_old_definition",
    "new_data_new_definition",
)


def _check_replay_math(cells: object, attribution: object, *, platform: bool = False) -> bool:
    """Do not mistake a caller-supplied true flag or rehashed fiction for math."""
    if not isinstance(cells, dict) or set(cells) != set(_CELL_KEYS) or not isinstance(attribution, dict):
        return False
    try:
        values = [Decimal(str(cells[key]["result"] if platform else cells[key])) for key in _CELL_KEYS]
        expected = four_way_attribution(*values)
        return (
            attribution.get("reconciles") is True
            and set(attribution) == set(expected)
            and all(Decimal(str(attribution[k])) == Decimal(str(v)) for k, v in expected.items() if k != "reconciles")
        )
    except (InvalidOperation, KeyError, TypeError, ValueError):
        return False


def create_platform_decision_receipt(payload: dict) -> dict:
    """Attach an integrity digest to persisted platform evidence, never a signature."""
    if not isinstance(payload, dict) or payload.get("schema_version") != "1.0":
        raise ValueError("Platform decision receipts require schema version 1.0.")
    receipt = dict(payload)
    receipt["integrity_sha256"] = hashlib.sha256(_canonical(receipt)).hexdigest()
    return receipt


def _validate_declared_scope(receipt: dict) -> bool:
    """Check consistency only; rehashing coordinated false claims is not authentication."""
    if "metric_scope" not in receipt:
        return True  # Legacy receipt has no registered scope.
    from datetime import datetime, timezone
    from uuid import UUID
    from zoneinfo import ZoneInfo
    import re
    try:
        scope, cells = receipt["metric_scope"], receipt["cells"]
        required = {"schema","source_id","name","unit","currency","grain","window_start_utc","window_end_utc","timezone","window_end_exclusive","original_sql_sha256","revised_sql_sha256","boundary"}
        if not isinstance(scope, dict) or set(scope) != required or scope["schema"] != "metrictrace.metric_pair_scope/1" or scope["window_end_exclusive"] is not True:
            return False
        UUID(scope["source_id"])
        for key in ("name","unit","grain","boundary"):
            if not isinstance(scope[key], str) or not scope[key].strip():
                return False
        if scope["currency"] is not None and (not isinstance(scope["currency"], str) or not re.fullmatch(r"[A-Z]{3}", scope["currency"])):
            return False
        ZoneInfo(scope["timezone"])
        def dt(value):
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None:
                raise ValueError("Timestamp has no explicit offset.")
            return parsed.astimezone(timezone.utc)
        if dt(scope["window_start_utc"]) >= dt(scope["window_end_utc"]):
            return False
        old_hash, new_hash = scope["original_sql_sha256"],scope["revised_sql_sha256"]
        if old_hash == new_hash or any(not isinstance(x,str) or not re.fullmatch(r"[a-f0-9]{64}",x) for x in (old_hash,new_hash)):
            return False
        metric_ids = set()
        for key, expected_hash in zip(_CELL_KEYS,(old_hash,new_hash,old_hash,new_hash)):
            definition, dataset = cells[key]["definition"], cells[key]["dataset"]
            if (definition["sql_hash"] != expected_hash or definition["unit"] != scope["unit"] or definition["currency"] != scope["currency"] or dataset["source_id"] != scope["source_id"]):
                return False
            metric_ids.add(UUID(definition["metric_id"]))
        if len(metric_ids) != 1:
            return False
        # Each diagonal and counterfactual must use the same persisted data
        # object and definition metadata for its respective axis.
        a,b,c,d=(cells[k] for k in _CELL_KEYS)
        if a["dataset"] != b["dataset"] or c["dataset"] != d["dataset"] or a["definition"] != c["definition"] or b["definition"] != d["definition"]:
            return False
        if a["dataset"]["id"] == c["dataset"]["id"] or a["definition"]["id"] == b["definition"]["id"]:
            return False
        if dt(a["dataset"]["captured_at"]) >= dt(c["dataset"]["captured_at"]):
            return False
        first,last=a["dataset"]["source_snapshot_at"],c["dataset"]["source_snapshot_at"]
        if first is not None and last is not None and dt(first)>dt(last):
            return False
        return True
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return False


def verify_platform_decision_receipt(receipt: dict) -> dict[str, object]:
    """Verify receipt content integrity; this does not authenticate an author."""
    if not isinstance(receipt, dict):
        return {"valid": False, "integrity_valid": False, "missing_fields": ["receipt"]}
    required = {"schema_version", "replay_id", "cells", "attribution", "integrity_sha256"}
    missing = sorted(required - set(receipt))
    digest = receipt.get("integrity_sha256")
    unsigned = {key: value for key, value in receipt.items() if key != "integrity_sha256"}
    integrity_valid = isinstance(digest, str) and digest == hashlib.sha256(_canonical(unsigned)).hexdigest()
    reconciliation_valid = _check_replay_math(receipt.get("cells"), receipt.get("attribution"), platform=True)
    scope_valid = _validate_declared_scope(receipt)
    return {
        "valid": not missing and receipt.get("schema_version") == "1.0" and integrity_valid and reconciliation_valid and scope_valid,
        "declared_scope_consistent": scope_valid if "metric_scope" in receipt else None,
        "integrity_valid": integrity_valid,
        "reconciliation_valid": reconciliation_valid,
        "missing_fields": missing,
        "note": "SHA-256 and declared scope checks establish internal consistency only; they do not authenticate authorship, source retention, or business meaning.",
    }


def generate_platform_investigation_report(receipt: dict) -> dict[str, object]:
    """Create an evidence-bounded brief from one verified platform receipt.

    This deliberately contains no model call. Every finding is a reference to
    persisted receipt content, so an AI-capable host can narrate the evidence
    without fabricating unrecorded causality or provenance.
    """
    verification = verify_platform_decision_receipt(receipt)
    if not verification["valid"]:
        raise ValueError("Platform investigation reports require a verified decision receipt.")
    attribution = receipt["attribution"]
    contracts = receipt.get("contract_outcomes", [])
    contract_findings = [
        {
            "kind": "contract_outcome",
            "status": outcome.get("status"),
            "contract_id": outcome.get("contract_id"),
            "dataset_version_id": outcome.get("dataset_version_id"),
            "evidence_path": f"contract_outcomes[{index}]",
        }
        for index, outcome in enumerate(contracts)
        if isinstance(outcome, dict)
    ]
    return {
        "schema_version": "1.0",
        "status": "VERIFIED",
        "scope": "platform_decision_receipt",
        "receipt_integrity_sha256": receipt["integrity_sha256"],
        "verification": verification,
        "findings": [
            {
                "kind": kind,
                "value": attribution[key],
                "evidence_path": f"attribution.{key}",
            }
            for kind, key in (
                ("observed_total_change", "total_change"),
                ("symmetric_data_contribution", "data_contribution"),
                ("symmetric_definition_contribution", "definition_contribution"),
                ("interaction_diagnostic", "interaction_effect"),
            )
        ],
        "contract_findings": contract_findings,
        "recommended_checks": [
            {
                "question": "Which retained dataset/version change explains the observed data contribution?",
                "evidence_boundary": "The receipt quantifies contribution but does not establish cause.",
            },
            {
                "question": "Does the interaction diagnostic warrant a segment-level replay?",
                "evidence_boundary": "Interaction is a numerical diagnostic, not an ownership finding.",
            },
        ],
        "limitations": [
            "Findings are deterministic restatements of verified receipt evidence.",
            "This report does not authenticate an author, prove source-system custody, or establish causality.",
            "No raw rows, credentials, or external AI services are included or contacted.",
        ],
    }


def _nonzero(value: object) -> bool:
    try:
        return Decimal(str(value)) != 0
    except (InvalidOperation, ValueError):
        return False


def _build_investigation_plan(
    brief: dict[str, object], evidence_digest: str, question: str | None
) -> dict[str, object]:
    """Build a bounded, evidence-only agent plan without invoking a model.

    User text is reduced to a digest. It never becomes planner instructions,
    SQL, a tool argument, or an LLM prompt.
    """
    if question is not None and (not isinstance(question, str) or len(question) > 2_000):
        raise ValueError("Investigation question must be text of at most 2,000 characters.")
    findings = brief.get("findings")
    if not isinstance(findings, list):
        raise ValueError("Investigation brief has no verified findings.")
    values = {
        str(item.get("kind")): item.get("value")
        for item in findings
        if isinstance(item, dict)
    }
    data_supported = _nonzero(values.get("symmetric_data_contribution"))
    definition_supported = _nonzero(values.get("symmetric_definition_contribution"))
    planned_tools = [
        {
            "tool": "verify_decision_receipt",
            "purpose": "Reconfirm the supplied receipt before further analysis.",
            "authorization": "read_only",
            "evidence_paths": ["verification"],
        }
    ]
    if data_supported:
        planned_tools.append(
            {
                "tool": "compare_dataset_versions",
                "purpose": "Inspect bounded changes for the observed data contribution.",
                "authorization": "read_only",
                "evidence_paths": ["findings[1]"],
            }
        )
    if definition_supported:
        planned_tools.append(
            {
                "tool": "compare_metric_definitions",
                "purpose": "Inspect static changes for the observed definition contribution.",
                "authorization": "read_only",
                "evidence_paths": ["findings[2]"],
            }
        )
    plan: dict[str, object] = {
        "schema_version": "1.0",
        "status": "VERIFIED",
        "scope": "deterministic_investigation_plan",
        "evidence_integrity_sha256": evidence_digest,
        "question": (
            {"supplied": True, "sha256": hashlib.sha256(question.encode("utf-8")).hexdigest(), "length": len(question)}
            if question
            else {"supplied": False}
        ),
        "hypotheses": [
            {"id": "data_change_contributed", "classification": "SUPPORTED" if data_supported else "REJECTED", "evidence_paths": ["findings[1]"]},
            {"id": "definition_change_contributed", "classification": "SUPPORTED" if definition_supported else "REJECTED", "evidence_paths": ["findings[2]"]},
            {"id": "business_root_cause", "classification": "INCONCLUSIVE", "reason": "Receipt attribution quantifies changes but cannot establish causality.", "evidence_paths": ["limitations"]},
        ],
        "tool_plan": planned_tools,
        "execution_budget": {
            "max_planned_tool_calls": len(planned_tools),
            "allowed_authorization": ["read_only"],
            "state_changing_tool_calls": 0,
            "external_ai_calls": 0,
        },
        "trace": [
            {"step": "verify_evidence", "outcome": "VERIFIED"},
            {"step": "classify_hypotheses", "outcome": "COMPLETED"},
            {"step": "select_tools", "outcome": "PLANNED_NOT_EXECUTED"},
        ],
        "limitations": [
            "The plan is deterministic and does not invoke an AI model or execute tools.",
            "Question text is untrusted and is not included in instructions or tool arguments.",
            "Only a host with separate authorization may execute a suggested tool.",
        ],
    }
    plan["integrity_sha256"] = hashlib.sha256(_canonical(plan)).hexdigest()
    return plan


def build_platform_investigation_plan(receipt: dict, question: str | None = None) -> dict[str, object]:
    """Plan bounded follow-up work from a verified persisted receipt."""
    brief = generate_platform_investigation_report(receipt)
    return _build_investigation_plan(brief, str(receipt["integrity_sha256"]), question)


def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def dataset_identities(
    datasets: str | Mapping[str, str], limits, *, allowed_roots: tuple[str, ...] = ()
) -> dict[str, dict[str, object]]:
    """Use basenames only—reports should not disclose local absolute paths."""
    paths = normalize_datasets(datasets, limits, allowed_roots)
    return {
        name: {
            "file_name": path.name,
            "sha256": _sha256_path(path),
            "size_bytes": path.stat().st_size,
        }
        for name, path in sorted(paths.items())
    }


def create_report(
    old_datasets,
    new_datasets,
    old_sql: str,
    new_sql: str,
    replay: dict,
    limits,
    parameters: dict | None = None,
    duration_ms: int = 0,
) -> dict:
    """Build the deterministic core report; timestamp is the only non-deterministic evidence field."""
    import duckdb

    validate_limits(limits)
    validate_replay_parameters(parameters, limits.allow_approximate_csv)
    if not _check_replay_math(replay.get("cells"), replay.get("attribution")):
        raise ValueError("Cannot create a receipt with inconsistent replay arithmetic.")
    if not _same_json(replay.get("execution_limits"), replay_limits_evidence(limits)):
        raise ValueError("Cannot create receipt: limits or numeric policy differ from executed replay.")
    schema_evidence = replay.get("schema_evidence")
    if not isinstance(schema_evidence, dict) or not isinstance(schema_evidence.get("old"),dict) or not isinstance(schema_evidence.get("new"),dict):
        raise ValueError("Cannot create receipt without executed snapshot schema evidence.")
    old_schema, new_schema = schema_evidence["old"], schema_evidence["new"]
    import sqlglot

    dataset_evidence = {
        "old_datasets": dataset_identities(old_datasets, limits),
        "new_datasets": dataset_identities(new_datasets, limits),
    }
    expected_mode = "approximate_permitted" if limits.allow_approximate_csv else "bounded_exact_numeric"
    if replay.get("numeric_mode") != expected_mode:
        raise ValueError("Cannot create a receipt with mismatched numeric mode.")
    if not _same_json(replay.get("pinned_input_evidence"), dataset_evidence):
        raise ValueError("Cannot create a receipt: source identities differ from the exact replayed snapshots.")
    definition_evidence = {
        "old_sql_sha256": hashlib.sha256(old_sql.encode("utf-8")).hexdigest(),
        "new_sql_sha256": hashlib.sha256(new_sql.encode("utf-8")).hexdigest(),
        "parameters": parameters or {},
        "csv_numeric_policy": {
            "decimal_types": limits.csv_decimal_types or {},
            "allow_approximate_csv": limits.allow_approximate_csv,
        },
    }
    expected_definition = {k: definition_evidence[k] for k in ("old_sql_sha256", "new_sql_sha256", "parameters")}
    if not _same_json(replay.get("definition_binding"), expected_definition):
        raise ValueError("Cannot create a receipt: supplied definitions or parameters differ from executed replay.")
    report = {
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "metrictrace_version": __version__,
        "duckdb_version": duckdb.__version__,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "inputs": {
            **dataset_evidence,
            **definition_evidence,
        },
        "schemas": {
            "old": old_schema,
            "new": new_schema,
            "compatibility": compare_dataset_schemas(old_schema, new_schema),
        },
        "replay": replay,
        "execution": {
            "duration_ms": duration_ms,
            "limits": replay_limits_evidence(limits),
            "warnings": [
                "Numeric mode permits floating-point or approximate data." if limits.allow_approximate_csv else "Bounded exact numeric mode; SQL semantics and input types still govern validity.",
                "Integrity confirms report contents, not author identity or re-execution against source files."
            ],
        },
        "decision_receipt": {
            "schema_version": DECISION_RECEIPT_SCHEMA_VERSION,
            "scope": "local_file_replay",
            "dataset_version_identifiers": None,
            "evidence": {**dataset_evidence, **definition_evidence},
            "execution_engine": {"metrictrace_version": __version__, "duckdb_version": duckdb.__version__},
            "compiler": {"name": "sqlglot", "version": sqlglot.__version__, "dialect": "duckdb"},
            "contract_outcomes": None,
            "limitations": [
                "Local file replay has no persisted platform dataset-version identifiers.",
                "Contract outcomes are absent unless a separate contract evaluation is attached by the caller.",
            ],
        },
    }
    report["integrity_sha256"] = hashlib.sha256(_canonical(report)).hexdigest()
    if not verify_report(report)["valid"]:
        raise ValueError("Cannot create a receipt with inconsistent evidence metadata.")
    return report


def _local_structure_errors(report: dict) -> list[str]:
    """Current reports must bind every repeated input and schema claim.
    Legacy schema 1.0 is deliberately not full verification; reproduce afresh.
    """
    errors = []
    if report.get("report_schema_version") != REPORT_SCHEMA_VERSION:
        return ["unsupported_or_legacy_report_schema"]
    def digest(value):
        return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    try:
        inputs, replay, schemas, execution, receipt = (report[k] for k in ("inputs", "replay", "schemas", "execution", "decision_receipt"))
        if not all(isinstance(x, dict) for x in (inputs, replay, schemas, execution, receipt)):
            return ["invalid_nested_object"]
        for side in ("old", "new"):
            identities, schema = inputs[side + "_datasets"], schemas[side]
            if not isinstance(identities, dict) or not identities or not isinstance(schema, dict) or set(identities) != set(schema):
                errors.append(side + "_datasets_schema_mismatch")
                continue
            for name, item in identities.items():
                if not isinstance(item, dict) or not digest(item.get("sha256")) or type(item.get("size_bytes")) is not int or item["size_bytes"] < 0 or not isinstance(item.get("file_name"), str):
                    errors.append(side + "_invalid_identity")
                    continue
                table = schema[name]
                if not isinstance(table, dict) or table.get("size_bytes") != item["size_bytes"] or table.get("format") not in {"csv", "parquet"} or not isinstance(table.get("columns"), list):
                    errors.append(side + "_invalid_schema")
                    continue
                columns = table["columns"]
                if not all(isinstance(column, dict) and isinstance(column.get("name"), str) and isinstance(column.get("type"), str) for column in columns):
                    errors.append(side + "_invalid_columns")
                elif len({column["name"].casefold() for column in columns}) != len(columns):
                    errors.append(side + "_duplicate_columns")
                if Path(item["file_name"]).suffix.lower().lstrip(".") != table["format"]:
                    errors.append(side + "_format_mismatch")
        if not errors and compare_dataset_schemas(schemas["old"], schemas["new"]) != schemas["compatibility"]:
            errors.append("schema_compatibility_mismatch")
        if not all(digest(inputs.get(field)) for field in ("old_sql_sha256", "new_sql_sha256")):
            errors.append("invalid_definition_hash")
        policy = inputs["csv_numeric_policy"]
        if not isinstance(policy, dict) or not isinstance(policy.get("decimal_types"), dict) or type(policy.get("allow_approximate_csv")) is not bool:
            errors.append("invalid_numeric_policy")
        else:
            mode = "approximate_permitted" if policy["allow_approximate_csv"] else "bounded_exact_numeric"
            if replay.get("numeric_mode") != mode or not _same_json(execution["limits"].get("allow_approximate_csv"), policy["allow_approximate_csv"]) or not _same_json(execution["limits"].get("csv_decimal_types"), policy["decimal_types"]):
                errors.append("numeric_policy_mismatch")
        if not isinstance(inputs.get("parameters"), dict):
            errors.append("invalid_parameter_object")
        # A claimed decimal declaration must exist and match both pinned
        # schemas; exact mode is incompatible with approximate native data.
        for side in ("old","new"):
            side_schema=schemas[side]
            for table in side_schema.values():
                for column in table["columns"]:
                    if not policy["allow_approximate_csv"] and re.search(r"\b(FLOAT|REAL|DOUBLE|UHUGEINT)\b",column["type"].upper()):
                        errors.append("approximate_schema_in_exact_mode")
            for table, declared in policy["decimal_types"].items():
                if table not in side_schema or not isinstance(declared,dict):
                    errors.append("declared_schema_missing_table")
                    continue
                actual={column["name"]:column["type"].replace(" ","").upper() for column in side_schema[table]["columns"]}
                for column, dtype in declared.items():
                    if not isinstance(dtype,str) or not re.fullmatch(r"DECIMAL\([0-9]{1,2},[0-9]{1,2}\)",dtype.replace(" ","").upper()) or actual.get(column)!=dtype.replace(" ","").upper():
                        errors.append("declared_schema_mismatch")
        try:
            validate_replay_parameters(inputs.get("parameters"), policy.get("allow_approximate_csv",False))
        except LocalReplayError:
            errors.append("invalid_parameters")
        if not _same_json(replay.get("pinned_input_evidence"), {key: inputs[key] for key in ("old_datasets", "new_datasets")}):
            errors.append("missing_or_mismatched_pinned_evidence")
        if receipt.get("schema_version") != DECISION_RECEIPT_SCHEMA_VERSION or receipt.get("scope") != "local_file_replay" or not _same_json(receipt.get("evidence"), inputs):
            errors.append("decision_receipt_evidence_mismatch")
        if not _same_json(replay.get("definition_binding"), {k:inputs[k] for k in ("old_sql_sha256","new_sql_sha256","parameters")}):
            errors.append("executed_definition_binding_mismatch")
        import duckdb, sqlglot
        expected_engine = {"metrictrace_version": __version__, "duckdb_version": duckdb.__version__}
        if receipt.get("execution_engine") != expected_engine or {key:report.get(key) for key in expected_engine} != expected_engine:
            errors.append("unsupported_or_mismatched_execution_engine")
        if receipt.get("compiler") != {"name":"sqlglot","version":sqlglot.__version__,"dialect":"duckdb"}:
            errors.append("unsupported_or_mismatched_compiler")
        if "dataset_version_identifiers" not in receipt or receipt["dataset_version_identifiers"] is not None or "contract_outcomes" not in receipt or receipt["contract_outcomes"] is not None:
            errors.append("invalid_local_platform_metadata")
        warnings, limitations = execution.get("warnings"), receipt.get("limitations")
        if not isinstance(warnings, list) or not all(isinstance(x, str) for x in warnings) or not isinstance(limitations, list) or not all(isinstance(x, str) for x in limitations):
            errors.append("invalid_execution_metadata")
        created = report["created_at_utc"]
        if not isinstance(created, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+00:00",created):
            errors.append("invalid_timestamp")
        else:
            datetime.fromisoformat(created)
        duration = execution["duration_ms"]
        limits = execution["limits"]
        timeout = limits["timeout_seconds"]
        if type(duration) is not int or duration < 0 or type(timeout) not in {int,float} or not math.isfinite(timeout) or timeout <= 0:
            errors.append("invalid_duration_or_timeout")
        if type(limits["threads"]) is not int or not 1 <= limits["threads"] <= 32:
            errors.append("invalid_thread_bound")
        if any(type(limits[k]) is not int or limits[k]<=0 for k in ("max_input_bytes","max_snapshot_bytes")):
            errors.append("invalid_byte_bound")
        if not _same_json(replay.get("execution_limits"), limits):
            errors.append("executed_limits_mismatch")
        if not _same_json(replay.get("schema_evidence"), {"old":schemas.get("old"),"new":schemas.get("new")}):
            errors.append("executed_schema_mismatch")
        identities = [item for side in ("old_datasets", "new_datasets") for item in inputs[side].values()]
        unique_sizes = {item["sha256"]:item["size_bytes"] for item in identities}
        snapshot_bytes = replay["pinned_snapshot_bytes"]
        if type(snapshot_bytes) is not int or not sum(unique_sizes.values()) <= snapshot_bytes <= sum(item["size_bytes"] for item in identities):
            errors.append("invalid_actual_snapshot_bytes")
        if snapshot_bytes > limits["max_snapshot_bytes"] or any(item["size_bytes"] > limits["max_input_bytes"] for item in identities):
            errors.append("identity_exceeds_execution_bounds")
        if type(limits["max_result_bytes"]) is not int or limits["max_result_bytes"] <= 0:
            errors.append("invalid_result_bound")
        elif any(not isinstance(cell,str) or len(cell.encode("utf-8"))>limits["max_result_bytes"] for cell in replay["cells"].values()):
            errors.append("scalar_exceeds_result_bound")
        if not isinstance(limits["memory_limit"], str) or not re.fullmatch(r"[1-9][0-9]*(?:\.[0-9]+)?\s*(?:B|KB|MB|GB|TB|KiB|MiB|GiB|TiB)", limits["memory_limit"], flags=re.I):
            errors.append("invalid_memory_limit")
    except (KeyError, TypeError, AttributeError, ValueError):
        errors.append("invalid_or_missing_nested_fields")
    return errors


def verify_report(report: dict) -> dict[str, object]:
    """Check structure, canonical digest, and mathematical reconciliation without rerunning SQL."""
    if not isinstance(report, dict):
        return {"valid": False, "missing_fields": ["report"], "integrity_valid": False, "reconciliation_valid": False, "complete_cells": False, "note": "Verification requires a JSON report object."}
    required = {
        "report_schema_version",
        "inputs",
        "schemas",
        "replay",
        "execution",
        "integrity_sha256",
    }
    missing = sorted(required - set(report))
    supplied = report.get("integrity_sha256", "")
    unsigned = {key: value for key, value in report.items() if key != "integrity_sha256"}
    integrity_valid = (
        isinstance(supplied, str) and supplied == hashlib.sha256(_canonical(unsigned)).hexdigest()
    )
    replay = report.get("replay")
    cells = replay.get("cells") if isinstance(replay, dict) else None
    attribution = replay.get("attribution") if isinstance(replay, dict) else None
    reconciliation_valid = _check_replay_math(cells, attribution)
    complete_cells = isinstance(cells, dict) and set(cells) == set(_CELL_KEYS)
    pinned = replay.get("pinned_input_evidence") if isinstance(replay, dict) else None
    inputs = report.get("inputs")
    pinned_matches = None if pinned is None else (
        isinstance(inputs, dict) and pinned == {
            "old_datasets": inputs.get("old_datasets"), "new_datasets": inputs.get("new_datasets"),
        }
    )
    structure_errors = _local_structure_errors(report)
    return {
        "valid": not missing and not structure_errors and integrity_valid and reconciliation_valid and complete_cells and pinned_matches is True,
        "structure_errors": structure_errors,
        "verification_scope": "unsigned_content_checksum_and_arithmetic_only",
        "pinned_input_evidence_matches": pinned_matches,
        "missing_fields": missing,
        "integrity_valid": integrity_valid,
        "reconciliation_valid": reconciliation_valid,
        "complete_cells": complete_cells,
        "note": "Verification checks supported report structure, unsigned checksum and arithmetic only. It does not authenticate an author or reproduce source data. Legacy reports require fresh execution.",
    }


def generate_investigation_report(report: dict) -> dict[str, object]:
    """Render an evidence-bounded investigation brief from a verified replay.

    This intentionally does not call an AI model.  Every finding points to a
    value already present in the integrity-checked report, so agent hosts can
    add their own narrative without being given unsupported causal claims.
    """
    verification = verify_report(report)
    if not verification["valid"]:
        raise ValueError("Investigation reports require a structurally complete, verified replay report.")
    attribution = report["replay"]["attribution"]
    compatibility = report["schemas"]["compatibility"]
    findings = [
        {
            "kind": kind,
            "value": attribution[key],
            "evidence_path": f"replay.attribution.{key}",
        }
        for kind, key in (
            ("observed_total_change", "total_change"),
            ("symmetric_data_contribution", "data_contribution"),
            ("symmetric_definition_contribution", "definition_contribution"),
            ("interaction_diagnostic", "interaction_effect"),
        )
    ]
    return {
        "schema_version": "1.0",
        "status": "VERIFIED",
        "report_integrity_sha256": report["integrity_sha256"],
        "verification": verification,
        "findings": findings,
        "schema_compatibility": {
            "compatible": compatibility.get("compatible"),
            "evidence_path": "schemas.compatibility",
        },
        "recommended_checks": [
            {
                "question": "Which declared data change explains the observed data contribution?",
                "evidence_boundary": "The receipt quantifies contribution but does not establish cause.",
            },
            {
                "question": "Does the interaction diagnostic warrant a segment-level replay?",
                "evidence_boundary": "The interaction is a numerical diagnostic, not an ownership finding.",
            },
        ],
        "limitations": [
            "Findings are deterministic restatements of the verified replay evidence.",
            "This report does not authenticate an author, prove source-system custody, or establish causality.",
            "No rows, local paths, credentials, or external AI services are included or contacted.",
        ],
    }


def build_investigation_plan(report: dict, question: str | None = None) -> dict[str, object]:
    """Plan bounded read-only follow-up work from a verified local replay report."""
    brief = generate_investigation_report(report)
    return _build_investigation_plan(brief, str(report["integrity_sha256"]), question)


def _input_mismatches(
    expected: object, supplied: str | Mapping[str, str], limits: LocalReplayLimits,
    allowed_roots: tuple[str, ...], label: str,
) -> list[dict[str, str]]:
    if not isinstance(expected, dict):
        return [{"kind": "missing_receipt_evidence", "detail": f"Receipt has no {label} dataset manifest."}]
    try:
        observed = dataset_identities(supplied, limits, allowed_roots=allowed_roots)
    except (LocalReplayError, OSError) as exc:
        return [{"kind": "input_unavailable", "detail": f"{label} datasets could not be authorized/read: {exc}"}]
    mismatches: list[dict[str, str]] = []
    for name in sorted(set(expected) | set(observed)):
        if name not in expected:
            mismatches.append({"kind": "unexpected_dataset", "detail": f"{label} dataset {name!r} is not declared by the receipt."})
        elif name not in observed:
            mismatches.append({"kind": "missing_dataset", "detail": f"{label} dataset {name!r} is unavailable."})
        elif expected[name] != observed[name]:
            mismatches.append({"kind": "dataset_identity_mismatch", "detail": f"{label} dataset {name!r} hash or size differs from the receipt."})
    return mismatches


def reproduce_report(
    report: dict,
    old_datasets: str | Mapping[str, str],
    new_datasets: str | Mapping[str, str],
    old_sql: str,
    new_sql: str,
    *,
    limits: LocalReplayLimits = LocalReplayLimits(),
    parameters: dict | None = None,
    allowed_roots: tuple[str, ...] = (),
) -> dict[str, object]:
    """Re-execute an authorized local report and distinguish evidence failures.

    This checks supplied file identities and SQL hashes before execution. It is
    deliberately not a signature or custody/provenance system.
    """
    verification = verify_report(report)
    inputs = report.get("inputs") if isinstance(report, dict) else None
    result: dict[str, object] = {
        "structural_valid": not verification["missing_fields"] and verification["complete_cells"],
        "integrity_valid": verification["integrity_valid"],
        "reconciliation_valid": verification["reconciliation_valid"],
        "environment": {"metrictrace_version": __version__},
        "reexecution": {"status": "NOT_ATTEMPTED", "mismatches": []},
        "limitations": [
            "Reproduction confirms only the supplied local evidence and execution environment.",
            "It does not authenticate an author, establish custody, or prove source-system provenance.",
        ],
    }
    if not isinstance(inputs, dict):
        result["reexecution"] = {
            "status": "MISSING_EVIDENCE",
            "mismatches": [{"kind": "missing_receipt_evidence", "detail": "Receipt inputs are unavailable."}],
        }
        return result
    if not verification["valid"]:
        result["reexecution"] = {"status": "INVALID_RECEIPT", "mismatches": [{"kind": "invalid_receipt", "detail": "Receipt structure, integrity or mathematical reconciliation failed."}]}
        return result
    mismatches = _input_mismatches(inputs.get("old_datasets"), old_datasets, limits, allowed_roots, "old")
    mismatches.extend(_input_mismatches(inputs.get("new_datasets"), new_datasets, limits, allowed_roots, "new"))
    for label, sql in (("old_sql_sha256", old_sql), ("new_sql_sha256", new_sql)):
        if inputs.get(label) != hashlib.sha256(sql.encode("utf-8")).hexdigest():
            mismatches.append({"kind": "definition_hash_mismatch", "detail": f"Supplied {label.removesuffix('_sha256')} differs from the receipt."})
    if not _same_json(inputs.get("parameters", {}), parameters or {}):
        mismatches.append({"kind": "parameter_mismatch", "detail": "Supplied parameters differ from the receipt."})
    policy = {"decimal_types": limits.csv_decimal_types or {}, "allow_approximate_csv": limits.allow_approximate_csv}
    if not _same_json(inputs.get("csv_numeric_policy", {"decimal_types": {}, "allow_approximate_csv": False}), policy):
        mismatches.append({"kind": "csv_numeric_policy_mismatch", "detail": "Supplied CSV numeric schema or approximation policy differs from the receipt."})
    if mismatches:
        result["reexecution"] = {"status": "INPUT_MISMATCH", "mismatches": mismatches}
        return result
    try:
        replay = run_local_four_way(
            old_datasets, new_datasets, old_sql, new_sql, limits, parameters, allowed_roots=allowed_roots
        )
    except (LocalReplayError, ValueError) as exc:
        result["reexecution"] = {
            "status": "EXECUTION_FAILED",
            "mismatches": [{"kind": "execution_error", "detail": str(exc)}],
        }
        return result
    expected_replay = report.get("replay")
    if not isinstance(expected_replay, dict):
        result["reexecution"] = {
            "status": "MISSING_EVIDENCE",
            "mismatches": [{"kind": "missing_receipt_evidence", "detail": "Receipt replay evidence is unavailable."}],
        }
        return result
    replay_mismatches = []
    pinned = replay.get("pinned_input_evidence")
    expected_pinned = {"old_datasets": inputs.get("old_datasets"), "new_datasets": inputs.get("new_datasets")}
    if pinned != expected_pinned:
        replay_mismatches.append({"kind": "snapshot_identity_mismatch", "detail": "The actual pinned bytes differ from the receipt."})
    for field in ("cells", "attribution", "definition_binding", "numeric_mode", "schema_evidence"):
        if not _same_json(expected_replay.get(field), replay.get(field)):
            replay_mismatches.append({"kind": "result_mismatch", "detail": f"Re-executed {field} differs from the receipt."})
    result["reexecution"] = {
        "status": "REPRODUCED" if not replay_mismatches else "RESULT_MISMATCH",
        "mismatches": replay_mismatches,
        "replay": replay,
    }
    return result


def markdown_report(report: dict) -> str:
    replay, attribution = report["replay"], report["replay"]["attribution"]
    cells = replay["cells"]
    compatibility = report["schemas"]["compatibility"]
    lines = [
        "# MetricTrace historical metric replay",
        "",
        "## Executive summary",
        "",
        f"The metric changed by **{attribution['total_change']}**. The three-part decomposition reconciles: **{attribution['reconciles']}**.",
        "",
        "## Four-way replay",
        "",
        "| Cell | Value |",
        "| --- | ---: |",
        *[f"| {name} | {value} |" for name, value in cells.items()],
        "",
        "## Attribution",
        "",
        "| Component | Value |",
        "| --- | ---: |",
        f"| Data main effect | {attribution['data_effect']} |",
        f"| Definition main effect | {attribution['definition_effect']} |",
        f"| Interaction diagnostic | {attribution['interaction_effect']} |",
        f"| Symmetric data contribution | {attribution['data_contribution']} |",
        f"| Symmetric definition contribution | {attribution['definition_contribution']} |",
        "",
        "## Schema compatibility",
        "",
        f"Compatible: **{compatibility['compatible']}**. Rename detection is disabled unless mappings are explicitly supplied.",
        "",
        "## Evidence and limitations",
        "",
        f"Report integrity SHA-256: `{report['integrity_sha256']}`.",
        "The calculation is numerical attribution, not causal inference. Integrity checking does not authenticate an author or re-execute the original datasets.",
        "",
        "## Suggested investigation",
        "",
        "Review the data and definition contributions separately, then inspect the interaction before assigning ownership.",
        "",
    ]
    return "\n".join(lines)
