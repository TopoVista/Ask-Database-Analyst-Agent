"""Standards-compatible stdio MCP server for real MetricTrace Lite operations."""

from __future__ import annotations

import os
import json
import subprocess
import sys
import time
import re
from pathlib import Path

from metrictrace_sdk.core import validate_metric_sql as validate_sql
from metrictrace_sdk.contracts import ContractError, evaluate_contracts as evaluate_local_contracts_engine
from metrictrace_sdk.cdc import CdcError, validate_cdc_batch
from metrictrace_sdk.dataset_diff import DatasetDiffError, compare_datasets
from metrictrace_sdk.regression import RegressionError
from metrictrace_sdk.join_audit import JoinAuditError, audit_sql_joins
from metrictrace_sdk.lineage import (
    LineageError,
    compare_sql_lineage,
    inspect_sql_lineage as inspect_static_lineage,
)
from metrictrace_sdk.local_replay import (
    LocalReplayError,
    LocalReplayLimits,
    inspect_datasets,
)
from metrictrace_sdk.reporting import (
    build_investigation_plan,
    create_report,
    generate_investigation_report as generate_investigation_brief,
    verify_report,
)


def _authorized_roots() -> tuple[str, ...]:
    """MCP callers cannot grant filesystem access by merely naming a path."""
    roots = tuple(
        part for part in os.getenv("METRICTRACE_ALLOWED_DATA_DIRS", "").split(os.pathsep) if part
    )
    if not roots:
        raise PermissionError(
            "Configure METRICTRACE_ALLOWED_DATA_DIRS before local MCP file access."
        )
    return roots


_MAX_MCP_TIMEOUT_SECONDS = 60
_MAX_MCP_THREADS = 4
_MAX_MCP_INPUT_BYTES = 256 * 1024 * 1024
_MEMORY_LIMIT = re.compile(r"^(64|128|256|512)\s*(?:MB|MiB)$", re.IGNORECASE)


def _limits(
    timeout_seconds: float, memory_limit: str, threads: int,
    csv_decimal_types: dict[str, dict[str, str]] | None = None,
    allow_approximate_csv: bool = False,
) -> LocalReplayLimits:
    """Return process-safe local limits; MCP callers cannot relax these caps."""
    if not 0 < timeout_seconds <= _MAX_MCP_TIMEOUT_SECONDS:
        raise ValueError(f"timeout_seconds must be between 0 and {_MAX_MCP_TIMEOUT_SECONDS}.")
    if not 1 <= threads <= _MAX_MCP_THREADS:
        raise ValueError(f"threads must be between 1 and {_MAX_MCP_THREADS}.")
    match = _MEMORY_LIMIT.fullmatch(memory_limit.strip())
    if not match:
        raise ValueError("memory_limit must be one of 64MB, 128MB, 256MB, or 512MB.")
    return LocalReplayLimits(
        timeout_seconds=timeout_seconds,
        memory_limit=f"{match.group(1)}MB",
        threads=threads,
        max_input_bytes=_MAX_MCP_INPUT_BYTES,
        max_snapshot_bytes=_MAX_MCP_INPUT_BYTES,
        csv_decimal_types=csv_decimal_types,
        allow_approximate_csv=allow_approximate_csv,
    )


def _worker_environment() -> dict[str, str]:
    """Do not pass API tokens or arbitrary inherited variables to SQL execution."""
    names = ("PATH", "SYSTEMROOT", "WINDIR", "HOME", "USERPROFILE", "TMP", "TEMP")
    environment = {name: os.environ[name] for name in names if name in os.environ}
    environment["PYTHONIOENCODING"] = "utf-8"
    return environment


def _remote_writes_allowed() -> bool:
    """Host configuration, never a model-supplied confirmation flag."""
    return os.getenv("METRICTRACE_ALLOW_REMOTE_WRITES", "").strip().lower() == "true"


def _host_write_denial() -> dict:
    return {"ok": False, "error": {"code": "remote_write_host_opt_in_required",
        "message": "Remote writes are disabled by default. An operator must opt in at the MCP host with METRICTRACE_ALLOW_REMOTE_WRITES=true and separately authorize the individual action."}}


def capability_status_payload() -> dict:
    """Report configuration only; do not probe an external account or reveal credentials."""
    return {
        "ok": True,
        "local_authorized_roots_configured": bool(os.getenv("METRICTRACE_ALLOWED_DATA_DIRS","").strip()),
        "remote_configuration_present": bool(os.getenv("METRICTRACE_REMOTE_API_URL","").strip() and os.getenv("METRICTRACE_REMOTE_TOKEN","").strip()),
        "remote_authentication": "not_tested",
        "remote_writes_host_enabled": _remote_writes_allowed(),
        "remote_writes_require_per_action_confirmation": True,
        "google_workspace": "authenticated REST connectors only; not MCP tools; live provider auth not verified",
        "agensi_workflows": "local workflow guidance only; no live marketplace authentication or paid execution",
        "limits": {"max_local_threads": _MAX_MCP_THREADS,"max_local_timeout_seconds":_MAX_MCP_TIMEOUT_SECONDS,"max_local_input_bytes":_MAX_MCP_INPUT_BYTES},
    }


def _remote_client():
    """Create an authenticated remote client only when explicit config exists."""
    from metrictrace_sdk.client import MetricTraceClient

    base_url = os.getenv("METRICTRACE_REMOTE_API_URL", "").strip()
    token = os.getenv("METRICTRACE_REMOTE_TOKEN", "").strip()
    if not base_url or not token:
        raise PermissionError(
            "Configure METRICTRACE_REMOTE_API_URL and METRICTRACE_REMOTE_TOKEN for remote MCP execution."
        )
    return MetricTraceClient(base_url, token)


def _run_worker(old_datasets, new_datasets, old_sql, new_sql, parameters, limits, roots) -> dict:
    payload = {
        "old_datasets": old_datasets, "new_datasets": new_datasets,
        "old_sql": old_sql, "new_sql": new_sql, "parameters": parameters,
        "allowed_roots": roots, "limits": limits.__dict__,
    }
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "metrictrace_sdk.mcp_worker"], input=json.dumps(payload), text=True,
            capture_output=True, cwd=Path(__file__).resolve().parents[1], env=_worker_environment(),
            timeout=limits.timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise LocalReplayError("Metric execution exceeded its wall-clock limit and was terminated.") from exc
    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise LocalReplayError("Metric worker ended without a structured result.") from exc
    if completed.returncode or not result.get("ok"):
        raise LocalReplayError(result.get("error", "Metric worker failed."))
    return result["replay"]


def _run_regression_worker(datasets, baseline_sql, candidate_sql, absolute_limit, percent_limit, limits, roots) -> dict:
    payload = {
        "operation": "regression", "datasets": datasets, "baseline_sql": baseline_sql,
        "candidate_sql": candidate_sql, "max_absolute_difference": absolute_limit,
        "max_percent_difference": percent_limit, "allowed_roots": roots,
        "limits": limits.__dict__,
    }
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "metrictrace_sdk.mcp_worker"], input=json.dumps(payload), text=True,
            capture_output=True, cwd=Path(__file__).resolve().parents[1], env=_worker_environment(),
            timeout=max(1, limits.timeout_seconds * 3), check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RegressionError("Regression worker exceeded its wall-clock limit and was terminated.") from exc
    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RegressionError("Regression worker ended without a structured result.") from exc
    if completed.returncode or not result.get("ok"):
        raise RegressionError(result.get("error", "Regression worker failed."))
    return result["regression"]


def _run_scalar_worker(datasets, sql, parameters, limits, roots) -> str:
    payload = {
        "operation": "scalar", "datasets": datasets, "sql": sql,
        "parameters": parameters, "allowed_roots": roots, "limits": limits.__dict__,
    }
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "metrictrace_sdk.mcp_worker"], input=json.dumps(payload), text=True,
            capture_output=True, cwd=Path(__file__).resolve().parents[1], env=_worker_environment(),
            timeout=limits.timeout_seconds, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise LocalReplayError("Metric execution exceeded its wall-clock limit and was terminated.") from exc
    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise LocalReplayError("Metric worker ended without a structured result.") from exc
    if completed.returncode or not result.get("ok"):
        raise LocalReplayError(result.get("error", "Metric worker failed."))
    return str(result["value"])


def build_server():
    try:
        from mcp.server.fastmcp import FastMCP
        from mcp.types import ToolAnnotations
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Install metrictrace-lite[mcp] to run the MetricTrace MCP server."
        ) from exc

    server = FastMCP("MetricTrace Lite")

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def get_capability_status() -> dict:
        """Return offline configuration status, not connection/authorization proof."""
        return capability_status_payload()


    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def validate_metric_sql(sql: str, allowed_tables: list[str] | None = None) -> dict:
        """Validate a read-only SQL metric without accessing data files."""
        try:
            return {
                "ok": True,
                "sql": validate_sql(sql, set(allowed_tables or ["source_data"])),
            }
        except ValueError as exc:
            return {"ok": False, "error": {"code": "invalid_sql", "message": str(exc)}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def inspect_dataset(datasets: dict[str, str]) -> dict:
        """Inspect authorized CSV/Parquet schemas; dataset records are never returned."""
        try:
            return {
                "ok": True,
                "schema": inspect_datasets(datasets, allowed_roots=_authorized_roots()),
            }
        except (LocalReplayError, PermissionError, ValueError) as exc:
            return {"ok": False, "error": {"code": "dataset_access_denied", "message": str(exc)}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def execute_historical_metric(
        datasets: dict[str, str],
        sql: str,
        parameters: dict[str, object] | None = None,
        timeout_seconds: float = 20,
        memory_limit: str = "256MB",
        threads: int = 1,
        csv_decimal_types: dict[str, dict[str, str]] | None = None,
        allow_approximate_csv: bool = False,
    ) -> dict:
        """Execute one read-only scalar metric over explicitly authorized historical files."""
        try:
            limits = _limits(timeout_seconds, memory_limit, threads, csv_decimal_types, allow_approximate_csv)
            value = _run_scalar_worker(datasets, sql, parameters, limits, _authorized_roots())
            return {"ok": True, "value": value}
        except (LocalReplayError, PermissionError, ValueError) as exc:
            return {
                "ok": False,
                "error": {"code": "historical_metric_rejected", "message": str(exc)},
            }

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def compare_local_datasets(
        old_dataset: str,
        new_dataset: str,
        key_columns: list[str] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict:
        """Compare authorized CSV/Parquet files using validated stable keys or multiset mode."""
        try:
            return {
                "ok": True,
                "comparison": compare_datasets(
                    old_dataset,
                    new_dataset,
                    key_columns=key_columns or [],
                    limit=limit,
                    offset=offset,
                    allowed_roots=_authorized_roots(),
                ),
            }
        except (DatasetDiffError, PermissionError, ValueError) as exc:
            return {"ok": False, "error": {"code": "dataset_comparison_rejected", "message": str(exc)}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def evaluate_local_contracts(datasets: dict[str, str], contracts: list[dict]) -> dict:
        """Evaluate typed data contracts against authorized local CSV/Parquet files."""
        try:
            report = evaluate_local_contracts_engine(datasets, contracts, allowed_roots=_authorized_roots())
            return {"ok": report["summary"]["mandatory_passed"], "contracts": report}
        except (ContractError, PermissionError, ValueError) as exc:
            return {"ok": False, "error": {"code": "contract_evaluation_rejected", "message": str(exc)}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def check_local_sql_regression(
        datasets: dict[str, str],
        baseline_sql: str,
        candidate_sql: str,
        max_absolute_difference: str | None = None,
        max_percent_difference: str | None = None,
    ) -> dict:
        """Run two metric definitions against identical authorized files and apply explicit gates."""
        try:
            report = _run_regression_worker(
                datasets, baseline_sql, candidate_sql, max_absolute_difference,
                max_percent_difference, _limits(20, "256MB", 1), _authorized_roots(),
            )
            return {"ok": report["status"] == "PASS", "regression": report}
        except (RegressionError, PermissionError, ValueError) as exc:
            return {"ok": False, "error": {"code": "regression_check_rejected", "message": str(exc)}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def audit_local_sql_joins(datasets: dict[str, str], sql: str) -> dict:
        """Profile supported equality joins using authorized local table files."""
        try:
            return {"ok": True, "audit": audit_sql_joins(datasets, sql, allowed_roots=_authorized_roots())}
        except (JoinAuditError, PermissionError, ValueError) as exc:
            return {"ok": False, "error": {"code": "join_audit_rejected", "message": str(exc)}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def inspect_sql_lineage(sql: str, allowed_tables: list[str]) -> dict:
        """Inspect static dependencies and output columns of authorized read-only metric SQL."""
        try:
            return {"ok": True, "lineage": inspect_static_lineage(sql, allowed_tables)}
        except (LineageError, ValueError) as exc:
            return {"ok": False, "error": {"code": "lineage_inspection_rejected", "message": str(exc)}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def compare_metric_definitions(
        baseline_sql: str, candidate_sql: str, allowed_tables: list[str]
    ) -> dict:
        """Compare static dependencies and output surface of two authorized metric SQL definitions."""
        try:
            return {
                "ok": True,
                "comparison": compare_sql_lineage(baseline_sql, candidate_sql, allowed_tables),
            }
        except (LineageError, ValueError) as exc:
            return {"ok": False, "error": {"code": "definition_comparison_rejected", "message": str(exc)}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def inspect_lineage(
        workspace_id: str,
        sql: str | None = None,
        allowed_tables: list[str] | None = None,
        definition_id: str | None = None,
        dataset_version_id: str | None = None,
    ) -> dict:
        """Inspect static SQL or traverse one persisted tenant-scoped lineage anchor."""
        try:
            if definition_id or dataset_version_id:
                if sql or bool(definition_id) == bool(dataset_version_id):
                    raise ValueError("Provide SQL with tables, or exactly one persisted lineage anchor.")
                return {
                    "ok": True,
                    "lineage": _remote_client().get_lineage_graph(
                        workspace_id,
                        definition_id=definition_id,
                        dataset_version_id=dataset_version_id,
                    ),
                }
            if not sql or not allowed_tables:
                raise ValueError("Static lineage inspection requires SQL and allowed_tables.")
            from metrictrace_sdk.models import StaticLineageRequest

            result = _remote_client().inspect_static_lineage(
                StaticLineageRequest(workspace_id, sql, allowed_tables)
            )
            return {"ok": True, "lineage": result.lineage}
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except ValueError as exc:
            return {"ok": False, "error": {"code": "lineage_inspection_rejected", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "remote_lineage_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def list_data_sources(workspace_id: str) -> dict:
        """List sources only through the configured authenticated MetricTrace tenant."""
        try:
            return {"ok": True, "sources": _remote_client().list_data_sources(workspace_id)}
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "data_sources_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def list_dataset_versions(
        workspace_id: str,
        source_id: str | None = None,
        known_at: str | None = None,
        source_observed_at: str | None = None,
    ) -> dict:
        """List immutable versions, optionally filtering one source's bitemporal history."""
        if (known_at or source_observed_at) and not source_id:
            return {
                "ok": False,
                "error": {
                    "code": "source_id_required",
                    "message": "Bitemporal version filters require an explicit source_id.",
                },
            }
        try:
            client = _remote_client()
            versions = (
                client.list_source_versions(
                    workspace_id, source_id, known_at, source_observed_at
                )
                if source_id
                else client.list_dataset_versions(workspace_id)
            )
            return {"ok": True, "dataset_versions": versions}
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "dataset_versions_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def list_metrics(workspace_id: str) -> dict:
        """List metric identities available to the configured authenticated tenant."""
        try:
            return {"ok": True, "metrics": _remote_client().list_metrics(workspace_id)}
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "metrics_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def get_replay_status(replay_id: str) -> dict:
        """Read one authorized persisted replay without changing its state."""
        try:
            return {"ok": True, "replay": _remote_client().get_replay(replay_id)}
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "replay_status_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def inspect_attribution(replay_id: str) -> dict:
        """Read persisted attribution for an authorized completed replay without re-execution."""
        try:
            replay = _remote_client().get_replay(replay_id)
            attribution = replay.get("attribution")
            if attribution is None:
                return {"ok": False, "error": {"code": "attribution_unavailable", "message": "Replay attribution is not available until completion."}}
            return {"ok": True, "replay_id": replay_id, "attribution": attribution}
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "attribution_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True))
    def capture_snapshot(workspace_id: str, source_id: str, confirm: bool = False) -> dict:
        """Queue a source snapshot with explicit host opt-in and caller confirmation; confirmation alone is not human approval."""
        if not confirm:
            return {
                "ok": False,
                "error": {"code": "explicit_confirmation_required", "message": "Set confirm=true to queue a snapshot capture."},
            }
        if not _remote_writes_allowed():
            return _host_write_denial()
        try:
            return {"ok": True, "capture": _remote_client().capture_snapshot(workspace_id, source_id)}
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "capture_snapshot_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True))
    def run_four_way_replay(
        workspace_id: str,
        old_version_id: str,
        new_version_id: str,
        old_definition_id: str,
        new_definition_id: str,
        confirm: bool = False,
    ) -> dict:
        """Queue an authorized four-way replay with host opt-in plus caller confirmation."""
        if not confirm:
            return {
                "ok": False,
                "error": {"code": "explicit_confirmation_required", "message": "Set confirm=true to queue a four-way replay."},
            }
        if not _remote_writes_allowed():
            return _host_write_denial()
        try:
            from metrictrace_sdk.models import FourWayReplayRequest

            replay = _remote_client().run_four_way_replay(
                FourWayReplayRequest(
                    workspace_id,
                    old_version_id,
                    new_version_id,
                    old_definition_id,
                    new_definition_id,
                )
            )
            return {
                "ok": True,
                "replay": {
                    "replay_id": replay.replay_id,
                    "status": replay.status,
                    "attribution": replay.attribution,
                },
            }
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "replay_submission_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def compare_dataset_versions(
        workspace_id: str, old_version_id: str, new_version_id: str, key_columns: list[str] | None = None
    ) -> dict:
        """Compare two immutable tenant-authorized dataset versions without file-path access."""
        try:
            return {"ok": True, "comparison": _remote_client().compare_dataset_versions(
                workspace_id, old_version_id, new_version_id, key_columns or []
            )}
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "dataset_comparison_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True))
    def evaluate_contracts(
        workspace_id: str, contract_id: str, dataset_version_id: str, confirm: bool = False
    ) -> dict:
        """Persist a contract evaluation with host opt-in plus caller confirmation."""
        if not confirm:
            return {"ok": False, "error": {"code": "explicit_confirmation_required", "message": "Set confirm=true to evaluate and persist contract evidence."}}
        if not _remote_writes_allowed():
            return _host_write_denial()
        try:
            return {"ok": True, "contracts": _remote_client().evaluate_contracts(
                workspace_id, contract_id, dataset_version_id
            )}
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "contract_evaluation_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def verify_decision_receipt(receipt_id: str) -> dict:
        """Retrieve the platform's deterministic integrity verification for one authorized receipt."""
        try:
            receipt = _remote_client().get_decision_receipt(receipt_id)
            return {"ok": bool(receipt.get("verification", {}).get("valid")), "receipt": receipt}
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "decision_receipt_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def run_local_metric_replay(
        old_datasets: dict[str, str],
        new_datasets: dict[str, str],
        old_sql: str,
        new_sql: str,
        parameters: dict[str, object] | None = None,
        timeout_seconds: float = 60,
        memory_limit: str = "256MB",
        threads: int = 1,
        csv_decimal_types: dict[str, dict[str, str]] | None = None,
        allow_approximate_csv: bool = False,
    ) -> dict:
        """Execute the four real replay cells within configured authorized directories."""
        try:
            limits = _limits(timeout_seconds, memory_limit, threads, csv_decimal_types, allow_approximate_csv)
            started = time.monotonic()
            replay = _run_worker(
                old_datasets,
                new_datasets,
                old_sql,
                new_sql,
                parameters,
                limits,
                _authorized_roots(),
            )
            report = create_report(
                old_datasets,
                new_datasets,
                old_sql,
                new_sql,
                replay,
                limits,
                parameters,
                round((time.monotonic() - started) * 1000),
            )
            return {"ok": True, "report": report}
        except (LocalReplayError, PermissionError, ValueError) as exc:
            return {"ok": False, "error": {"code": "local_replay_rejected", "message": str(exc)}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def verify_replay_report(report: dict) -> dict:
        """Verify a report digest and numerical reconciliation; it does not re-execute data."""
        return {"ok": True, "verification": verify_report(report)}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def generate_investigation_report(
        report: dict | None = None, receipt_id: str | None = None
    ) -> dict:
        """Create a deterministic brief from a verified local report or authorized receipt."""
        if (report is None) == (receipt_id is None):
            return {
                "ok": False,
                "error": {
                    "code": "exactly_one_evidence_source_required",
                    "message": "Provide exactly one of report or receipt_id.",
                },
            }
        try:
            if receipt_id:
                return {
                    "ok": True,
                    "investigation": _remote_client().get_decision_receipt_investigation(
                        receipt_id
                    ),
                }
            return {"ok": True, "investigation": generate_investigation_brief(report)}
        except PermissionError as exc:
            return {
                "ok": False,
                "error": {"code": "remote_configuration_required", "message": str(exc)},
            }
        except ValueError as exc:
            return {"ok": False, "error": {"code": "unverified_evidence", "message": str(exc)}}
        except Exception as exc:
            return {
                "ok": False,
                "error": {"code": "investigation_rejected", "message": str(exc)[:512]},
            }

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def plan_investigation(
        report: dict | None = None, receipt_id: str | None = None, question: str | None = None
    ) -> dict:
        """Create a bounded, read-only evidence plan; no planned tool is executed."""
        if (report is None) == (receipt_id is None):
            return {"ok": False, "error": {"code": "exactly_one_evidence_source_required", "message": "Provide exactly one of report or receipt_id."}}
        try:
            if receipt_id:
                plan = _remote_client().plan_decision_receipt_investigation(receipt_id, question)
            else:
                plan = build_investigation_plan(report, question)
            return {"ok": True, "plan": plan}
        except PermissionError as exc:
            return {"ok": False, "error": {"code": "remote_configuration_required", "message": str(exc)}}
        except ValueError as exc:
            return {"ok": False, "error": {"code": "unverified_evidence", "message": str(exc)}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "investigation_plan_rejected", "message": str(exc)[:512]}}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def validate_cdc_events(events: list[dict], checkpoint_lsn: str | None = None) -> dict:
        """Validate bounded CDC event ordering before a transport advances an LSN checkpoint."""
        try:
            return {"ok": True, "cdc": validate_cdc_batch(events, checkpoint_lsn)}
        except CdcError as exc:
            return {"ok": False, "error": {"code": "cdc_events_rejected", "message": str(exc)}}

    return server


def main() -> None:
    build_server().run(transport="stdio")


if __name__ == "__main__":
    main()
