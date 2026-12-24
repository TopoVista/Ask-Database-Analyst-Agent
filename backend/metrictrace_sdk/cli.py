"""Stable JSON-first command-line interface for MetricTrace Lite."""

from __future__ import annotations

import argparse
import json
import time
from contextlib import ExitStack
from decimal import Decimal, InvalidOperation
from importlib.resources import as_file, files
from pathlib import Path

from metrictrace_sdk import __version__
from metrictrace_sdk.client import RemoteMetricTraceError
from metrictrace_sdk.core import four_way_attribution, validate_metric_sql
from metrictrace_sdk.contracts import ContractError, evaluate_contracts
from metrictrace_sdk.cdc import CdcError, validate_cdc_batch
from metrictrace_sdk.dataset_diff import DatasetDiffError, compare_datasets, dataset_diff_markdown
from metrictrace_sdk.regression import RegressionError, check_sql_regression
from metrictrace_sdk.join_audit import JoinAuditError, audit_sql_joins
from metrictrace_sdk.lineage import LineageError, compare_sql_lineage, inspect_sql_lineage
from metrictrace_sdk.local_replay import (
    LocalReplayError,
    LocalReplayLimits,
    inspect_datasets,
    run_local_four_way,
)
from metrictrace_sdk.reporting import (
    build_investigation_plan,
    create_report,
    generate_investigation_report,
    markdown_report,
    reproduce_report,
    verify_report,
)

EXIT_OK, EXIT_USAGE, EXIT_REMOTE, EXIT_POLICY, EXIT_RESOURCE, EXIT_EXECUTION = range(6)


def _emit(payload: dict, code: int = EXIT_OK, human: bool = False) -> int:
    print(
        payload.get("summary", "")
        if human and payload.get("ok")
        else json.dumps(payload, sort_keys=True, default=str)
    )
    return code


def _read_sql(inline: str | None, file_name: str | None, label: str) -> str:
    if bool(inline) == bool(file_name):
        raise ValueError(f"Specify exactly one of --{label}-sql or --{label}-sql-file.")
    if inline:
        return inline
    try:
        return Path(file_name).read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"The {label} SQL file could not be read.") from exc


def _manifest(path: str | None, dataset: str | None, label: str) -> str | dict[str, str]:
    if bool(path) == bool(dataset):
        raise ValueError(f"Specify exactly one of --{label}-dataset or --{label}-manifest.")
    if dataset:
        return dataset
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"The {label} manifest must be a readable JSON object.") from exc
    if not isinstance(raw, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in raw.items()
    ):
        raise ValueError(f"The {label} manifest must map logical table names to file paths.")
    base = Path(path).resolve().parent
    return {
        name: str((base / value).resolve()) if not Path(value).is_absolute() else value
        for name, value in raw.items()
    }


def _parameters(raw: str | None) -> dict[str, object] | None:
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("--parameters must contain a JSON object.") from exc
    if not isinstance(value, dict):
        raise ValueError("--parameters must contain a JSON object.")
    return value


def _contracts(path: str) -> list[dict]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("--contracts must be a readable JSON contract document.") from exc
    contracts = payload.get("contracts") if isinstance(payload, dict) else payload
    if not isinstance(contracts, list) or not all(isinstance(contract, dict) for contract in contracts):
        raise ValueError("--contracts must be a JSON list or object containing a contracts list.")
    return contracts


def _limits(args) -> LocalReplayLimits:
    if args.timeout_seconds <= 0 or args.threads <= 0:
        raise ValueError("Timeout and thread limits must be positive.")
    csv_types_raw = getattr(args, "csv_decimal_types", None)
    csv_types = json.loads(csv_types_raw) if csv_types_raw else None
    if csv_types is not None and (not isinstance(csv_types, dict) or not all(isinstance(k, str) and isinstance(v, dict) for k, v in csv_types.items())):
        raise ValueError("--csv-decimal-types must be a JSON object mapping logical tables to column types.")
    return LocalReplayLimits(
        timeout_seconds=args.timeout_seconds, memory_limit=args.memory_limit, threads=args.threads,
        csv_decimal_types=csv_types, allow_approximate_csv=getattr(args, "allow_approximate_csv", False),
    )


def _write_output(content: str, destination: str | None) -> None:
    if destination:
        Path(destination).write_text(content, encoding="utf-8")


def _local_replay(args, old_datasets=None, new_datasets=None, old_sql=None, new_sql=None) -> dict:
    limits = _limits(args)
    old_datasets = (
        old_datasets
        if old_datasets is not None
        else _manifest(args.old_manifest, args.old_dataset, "old")
    )
    new_datasets = (
        new_datasets
        if new_datasets is not None
        else _manifest(args.new_manifest, args.new_dataset, "new")
    )
    old_sql = old_sql if old_sql is not None else _read_sql(args.old_sql, args.old_sql_file, "old")
    new_sql = new_sql if new_sql is not None else _read_sql(args.new_sql, args.new_sql_file, "new")
    parameters = _parameters(args.parameters)
    started = time.monotonic()
    replay = run_local_four_way(old_datasets, new_datasets, old_sql, new_sql, limits, parameters)
    return create_report(
        old_datasets,
        new_datasets,
        old_sql,
        new_sql,
        replay,
        limits,
        parameters,
        round((time.monotonic() - started) * 1000),
    )


def _add_local_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--old-dataset")
    parser.add_argument("--new-dataset")
    parser.add_argument("--old-manifest", help="JSON table-to-authorized-file mapping")
    parser.add_argument("--new-manifest", help="JSON table-to-authorized-file mapping")
    parser.add_argument("--old-sql")
    parser.add_argument("--new-sql")
    parser.add_argument("--old-sql-file")
    parser.add_argument("--new-sql-file")
    parser.add_argument("--parameters", help="JSON object of DuckDB named query parameters")
    parser.add_argument("--csv-decimal-types", help='JSON logical table → column → DECIMAL(p,s) schema')
    parser.add_argument("--allow-approximate-csv", "--allow-approximate-numeric", action="store_true", help="Explicitly permit approximate source values and SQL arithmetic (not suitable for exact financial values)")
    parser.add_argument("--timeout-seconds", type=float, default=20)
    parser.add_argument("--memory-limit", default="256MB")
    parser.add_argument("--threads", type=int, default=1)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="metrictrace", description="MetricTrace Lite deterministic historical replay"
    )
    parser.add_argument("--version", action="version", version=f"metrictrace {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("version", help="Print installed Lite version")
    attribute = sub.add_parser("attribute", help="Compute attribution for four supplied cells")
    for label in ("a", "b", "c", "d"):
        attribute.add_argument(f"--{label}", required=True, help="Decimal metric value")
    validate = sub.add_parser("validate-sql", help="Validate a read-only metric SQL definition")
    validate.add_argument("--sql")
    validate.add_argument("--sql-file")
    validate.add_argument(
        "--tables", default="source_data", help="Comma-separated authorized logical tables"
    )
    inspect = sub.add_parser("inspect", help="Inspect authorized schemas without returning rows")
    inspect.add_argument("--dataset")
    inspect.add_argument("--manifest")
    inspect.add_argument("--memory-limit", default="256MB")
    inspect.add_argument("--timeout-seconds", type=float, default=20)
    inspect.add_argument("--threads", type=int, default=1)
    diff = sub.add_parser("dataset-diff", help="Compare two authorized CSV or Parquet datasets")
    diff.add_argument("--old-dataset", required=True)
    diff.add_argument("--new-dataset", required=True)
    diff.add_argument("--keys", default="", help="Comma-separated stable key columns; omit for multiset comparison")
    diff.add_argument("--limit", type=int, default=100)
    diff.add_argument("--offset", type=int, default=0)
    diff.add_argument("--timeout-seconds", type=float, default=20)
    diff.add_argument("--memory-limit", default="256MB")
    diff.add_argument("--threads", type=int, default=1)
    diff.add_argument("--format", choices=("json", "markdown"), default="json")
    diff.add_argument("--output")
    contracts = sub.add_parser("contracts-evaluate", help="Evaluate declarative contracts against authorized local files")
    contracts.add_argument("--dataset-manifest", required=True, help="JSON mapping of logical table names to CSV/Parquet files")
    contracts.add_argument("--contracts", required=True, help="JSON list or {contracts: [...]} document")
    contracts.add_argument("--timeout-seconds", type=float, default=20)
    contracts.add_argument("--memory-limit", default="256MB")
    contracts.add_argument("--threads", type=int, default=1)
    regression = sub.add_parser("regression-check", help="Run baseline and candidate metric SQL against the same data")
    regression.add_argument("--dataset")
    regression.add_argument("--manifest")
    regression.add_argument("--baseline-sql")
    regression.add_argument("--candidate-sql")
    regression.add_argument("--baseline-sql-file")
    regression.add_argument("--candidate-sql-file")
    regression.add_argument("--parameters")
    regression.add_argument("--max-absolute-difference")
    regression.add_argument("--max-percent-difference")
    regression.add_argument("--timeout-seconds", type=float, default=20)
    regression.add_argument("--memory-limit", default="256MB")
    regression.add_argument("--threads", type=int, default=1)
    join_audit = sub.add_parser("join-audit", help="Profile supported SQL join cardinality against authorized local files")
    join_audit.add_argument("--dataset-manifest", required=True)
    join_audit.add_argument("--sql")
    join_audit.add_argument("--sql-file")
    join_audit.add_argument("--timeout-seconds", type=float, default=20)
    join_audit.add_argument("--memory-limit", default="256MB")
    join_audit.add_argument("--threads", type=int, default=1)
    lineage = sub.add_parser("lineage-inspect", help="Inspect static dependencies of authorized read-only metric SQL")
    lineage.add_argument("--sql")
    lineage.add_argument("--sql-file")
    lineage.add_argument("--tables", required=True, help="Comma-separated authorized logical tables")
    lineage_compare = sub.add_parser("lineage-compare", help="Compare static dependencies of two authorized SQL definitions")
    lineage_compare.add_argument("--baseline-sql")
    lineage_compare.add_argument("--candidate-sql")
    lineage_compare.add_argument("--baseline-sql-file")
    lineage_compare.add_argument("--candidate-sql-file")
    lineage_compare.add_argument("--tables", required=True, help="Comma-separated authorized logical tables")
    replay = sub.add_parser("local-replay", help="Run a four-way replay over approved local files")
    _add_local_options(replay)
    replay.add_argument("--format", choices=("json", "markdown"), default="json")
    replay.add_argument("--output")
    replay.add_argument("--human", action="store_true")
    demo = sub.add_parser("demo", help="Run the bundled synthetic revenue replay")
    _add_local_options(demo)
    demo.add_argument("--format", choices=("json", "markdown"), default="json")
    demo.add_argument("--output")
    demo.add_argument("--human", action="store_true")
    verify = sub.add_parser(
        "verify-report", help="Verify report integrity and numerical reconciliation"
    )
    verify.add_argument("--report", required=True)
    investigation = sub.add_parser(
        "investigation-report",
        help="Generate a deterministic evidence-grounded brief from a verified replay report",
    )
    investigation.add_argument("--report", required=True)
    investigation_plan = sub.add_parser(
        "investigation-plan",
        help="Plan bounded read-only follow-up checks from a verified replay report",
    )
    investigation_plan.add_argument("--report", required=True)
    investigation_plan.add_argument("--question", help="Untrusted question text; never used as a tool instruction")
    cdc = sub.add_parser("cdc-validate", help="Validate ordered PostgreSQL logical-decoding event metadata")
    cdc.add_argument("--events", required=True, help="JSON array of bounded CDC event metadata")
    cdc.add_argument("--checkpoint-lsn")
    reproduce = sub.add_parser(
        "reproduce-report", help="Re-execute authorized local evidence for a supplied replay report"
    )
    reproduce.add_argument("--report", required=True)
    _add_local_options(reproduce)
    remote = sub.add_parser(
        "replay", help="Submit a replay to an authenticated MetricTrace Platform"
    )
    remote.add_argument("--api-url", required=True)
    remote.add_argument("--token", default="")
    for name in (
        "workspace-id",
        "old-version-id",
        "new-version-id",
        "old-definition-id",
        "new-definition-id",
    ):
        remote.add_argument(f"--{name}", required=True)
    status = sub.add_parser("replay-status", help="Read persisted remote replay status")
    status.add_argument("--api-url", required=True)
    status.add_argument("--token", default="")
    status.add_argument("--replay-id", required=True)
    receipt_investigation = sub.add_parser(
        "receipt-investigation", help="Read a deterministic brief for an authenticated decision receipt"
    )
    receipt_investigation.add_argument("--api-url", required=True)
    receipt_investigation.add_argument("--token", default="")
    receipt_investigation.add_argument("--receipt-id", required=True)
    receipt_plan = sub.add_parser(
        "receipt-investigation-plan", help="Plan read-only checks for an authenticated decision receipt"
    )
    receipt_plan.add_argument("--api-url", required=True)
    receipt_plan.add_argument("--token", default="")
    receipt_plan.add_argument("--receipt-id", required=True)
    receipt_plan.add_argument("--question", help="Untrusted question text; never used as a tool instruction")
    remote_lineage = sub.add_parser(
        "remote-lineage-inspect", help="Inspect authorized SQL through an authenticated MetricTrace Platform"
    )
    remote_lineage.add_argument("--api-url", required=True)
    remote_lineage.add_argument("--token", default="")
    remote_lineage.add_argument("--workspace-id", required=True)
    remote_lineage.add_argument("--sql")
    remote_lineage.add_argument("--sql-file")
    remote_lineage.add_argument("--tables", required=True, help="Comma-separated authorized logical tables")
    remote_lineage_list = sub.add_parser(
        "remote-lineage-list", help="List persisted authorized MetricTrace lineage evidence"
    )
    remote_lineage_list.add_argument("--api-url", required=True)
    remote_lineage_list.add_argument("--token", default="")
    remote_lineage_list.add_argument("--workspace-id", required=True)
    remote_lineage_list.add_argument("--definition-id")
    remote_lineage_list.add_argument("--dataset-version-id")
    remote_lineage_graph = sub.add_parser(
        "remote-lineage-graph", help="Traverse retained version-bound static lineage"
    )
    remote_lineage_graph.add_argument("--api-url", required=True)
    remote_lineage_graph.add_argument("--token", default="")
    remote_lineage_graph.add_argument("--workspace-id", required=True)
    remote_lineage_graph.add_argument("--definition-id")
    remote_lineage_graph.add_argument("--dataset-version-id")
    remote_cdc = sub.add_parser(
        "remote-cdc-ingest", help="Ingest a bounded CDC batch through an authenticated MetricTrace Platform"
    )
    remote_cdc.add_argument("--api-url", required=True)
    remote_cdc.add_argument("--token", default="")
    remote_cdc.add_argument("--workspace-id", required=True)
    remote_cdc.add_argument("--source-id", required=True)
    remote_cdc.add_argument("--events", required=True, help="JSON array of bounded CDC event metadata")
    remote_cdc_status = sub.add_parser(
        "remote-cdc-status", help="Read authenticated CDC acknowledgement metadata"
    )
    remote_cdc_status.add_argument("--api-url", required=True)
    remote_cdc_status.add_argument("--token", default="")
    remote_cdc_status.add_argument("--workspace-id", required=True)
    remote_cdc_status.add_argument("--source-id", required=True)
    incidents = sub.add_parser("incidents-list", help="List authenticated MetricTrace incidents")
    incidents.add_argument("--api-url", required=True)
    incidents.add_argument("--token", default="")
    incidents.add_argument("--workspace-id", required=True)
    notification_targets = sub.add_parser(
        "incident-notification-targets-list",
        help="List owner-authorized incident notification destinations",
    )
    notification_targets.add_argument("--api-url", required=True)
    notification_targets.add_argument("--token", default="")
    notification_targets.add_argument("--workspace-id", required=True)
    notification_enable = sub.add_parser(
        "incident-notification-enable",
        help="Explicitly enable the caller's connected Slack destination for incident alerts",
    )
    notification_enable.add_argument("--api-url", required=True)
    notification_enable.add_argument("--token", default="")
    notification_enable.add_argument("--workspace-id", required=True)
    notification_enable.add_argument("--channel", help="Slack channel ID or name; omit only for an incoming webhook")
    notification_disable = sub.add_parser(
        "incident-notification-disable",
        help="Disable an owner-authorized incident notification destination",
    )
    notification_disable.add_argument("--api-url", required=True)
    notification_disable.add_argument("--token", default="")
    notification_disable.add_argument("--workspace-id", required=True)
    notification_disable.add_argument("--target-id", required=True)
    audit_events = sub.add_parser("audit-events-list", help="List owner-authorized workspace audit events")
    audit_events.add_argument("--api-url", required=True)
    audit_events.add_argument("--token", default="")
    audit_events.add_argument("--workspace-id", required=True)
    audit_events.add_argument("--limit", type=int, default=100)
    observations = sub.add_parser(
        "observations-list", help="List recorded executions for an authenticated metric definition"
    )
    observations.add_argument("--api-url", required=True)
    observations.add_argument("--token", default="")
    observations.add_argument("--workspace-id", required=True)
    observations.add_argument("--definition-id", required=True)
    observations.add_argument("--limit", type=int, default=100)
    observation_schedules = sub.add_parser(
        "observation-schedules-list", help="List authenticated metric observation schedules"
    )
    observation_schedules.add_argument("--api-url", required=True)
    observation_schedules.add_argument("--token", default="")
    observation_schedules.add_argument("--workspace-id", required=True)
    observation_schedule_create = sub.add_parser(
        "observation-schedule-create", help="Explicitly enable an authenticated metric observation schedule"
    )
    observation_schedule_create.add_argument("--api-url", required=True)
    observation_schedule_create.add_argument("--token", default="")
    observation_schedule_create.add_argument("--workspace-id", required=True)
    observation_schedule_create.add_argument("--definition-id", required=True)
    observation_schedule_create.add_argument("--source-id", required=True)
    observation_schedule_create.add_argument("--interval-seconds", required=True, type=int)
    observation_schedule_deactivate = sub.add_parser(
        "observation-schedule-deactivate", help="Disable an authenticated metric observation schedule"
    )
    observation_schedule_deactivate.add_argument("--api-url", required=True)
    observation_schedule_deactivate.add_argument("--token", default="")
    observation_schedule_deactivate.add_argument("--workspace-id", required=True)
    observation_schedule_deactivate.add_argument("--schedule-id", required=True)
    system_health = sub.add_parser("system-health", help="Read authenticated aggregate queue health")
    system_health.add_argument("--api-url", required=True)
    system_health.add_argument("--token", default="")
    system_health.add_argument("--workspace-id", required=True)
    incident_inspect = sub.add_parser(
        "incident-inspect", help="Read authenticated retained incident evidence"
    )
    incident_inspect.add_argument("--api-url", required=True)
    incident_inspect.add_argument("--token", default="")
    incident_inspect.add_argument("--incident-id", required=True)
    source_versions = sub.add_parser(
        "source-versions", help="List immutable bitemporal history for one authenticated source"
    )
    source_versions.add_argument("--api-url", required=True)
    source_versions.add_argument("--token", default="")
    source_versions.add_argument("--workspace-id", required=True)
    source_versions.add_argument("--source-id", required=True)
    source_versions.add_argument("--known-at", help="ISO-8601 system knowledge-time cutoff")
    source_versions.add_argument(
        "--source-observed-at", help="ISO-8601 source snapshot-time cutoff"
    )
    transition = sub.add_parser("incident-transition", help="Transition an authenticated MetricTrace incident")
    transition.add_argument("--api-url", required=True)
    transition.add_argument("--token", default="")
    transition.add_argument("--incident-id", required=True)
    transition.add_argument(
        "--status", required=True, choices=("ACKNOWLEDGED", "INVESTIGATING", "RESOLVED", "REOPENED")
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "version":
            return _emit({"ok": True, "version": __version__})
        if args.command == "attribute":
            values = (Decimal(getattr(args, label)) for label in ("a", "b", "c", "d"))
            return _emit({"ok": True, "attribution": four_way_attribution(*values)})
        if args.command == "validate-sql":
            return _emit(
                {
                    "ok": True,
                    "sql": validate_metric_sql(
                        _read_sql(args.sql, args.sql_file, "metric"), set(args.tables.split(","))
                    ),
                }
            )
        if args.command == "inspect":
            return _emit(
                {
                    "ok": True,
                    "schema": inspect_datasets(
                        _manifest(args.manifest, args.dataset, "dataset"), _limits(args)
                    ),
                }
            )
        if args.command == "dataset-diff":
            report = compare_datasets(
                args.old_dataset,
                args.new_dataset,
                key_columns=[key.strip() for key in args.keys.split(",") if key.strip()],
                limit=args.limit,
                offset=args.offset,
                limits=_limits(args),
            )
            rendered = dataset_diff_markdown(report) if args.format == "markdown" else json.dumps(report, sort_keys=True, indent=2, default=str)
            _write_output(rendered, args.output)
            return _emit({"ok": True, "comparison": report} if not args.output else {"ok": True, "output": args.output, "fingerprint": report["fingerprint"]})
        if args.command == "contracts-evaluate":
            report = evaluate_contracts(
                _manifest(args.dataset_manifest, None, "dataset"),
                _contracts(args.contracts),
                limits=_limits(args),
            )
            return _emit({"ok": report["summary"]["mandatory_passed"], "contracts": report}, EXIT_OK if report["summary"]["mandatory_passed"] else EXIT_EXECUTION)
        if args.command == "regression-check":
            report = check_sql_regression(
                _manifest(args.manifest, args.dataset, "dataset"),
                _read_sql(args.baseline_sql, args.baseline_sql_file, "baseline"),
                _read_sql(args.candidate_sql, args.candidate_sql_file, "candidate"),
                max_absolute_difference=args.max_absolute_difference,
                max_percent_difference=args.max_percent_difference,
                parameters=_parameters(args.parameters),
                limits=_limits(args),
            )
            return _emit({"ok": report["status"] == "PASS", "regression": report}, EXIT_OK if report["status"] == "PASS" else EXIT_POLICY)
        if args.command == "join-audit":
            report = audit_sql_joins(
                _manifest(args.dataset_manifest, None, "dataset"),
                _read_sql(args.sql, args.sql_file, "join"),
                limits=_limits(args),
            )
            return _emit({"ok": True, "audit": report})
        if args.command == "lineage-inspect":
            report = inspect_sql_lineage(
                _read_sql(args.sql, args.sql_file, "metric"),
                [table.strip() for table in args.tables.split(",") if table.strip()],
            )
            return _emit({"ok": True, "lineage": report})
        if args.command == "lineage-compare":
            report = compare_sql_lineage(
                _read_sql(args.baseline_sql, args.baseline_sql_file, "baseline"),
                _read_sql(args.candidate_sql, args.candidate_sql_file, "candidate"),
                [table.strip() for table in args.tables.split(",") if table.strip()],
            )
            return _emit({"ok": True, "lineage_comparison": report})
        if args.command == "verify-report":
            verdict = verify_report(json.loads(Path(args.report).read_text(encoding="utf-8")))
            return _emit(
                {"ok": verdict["valid"], "verification": verdict},
                EXIT_OK if verdict["valid"] else EXIT_EXECUTION,
            )
        if args.command == "investigation-report":
            investigation = generate_investigation_report(
                json.loads(Path(args.report).read_text(encoding="utf-8"))
            )
            return _emit({"ok": True, "investigation": investigation})
        if args.command == "investigation-plan":
            plan = build_investigation_plan(
                json.loads(Path(args.report).read_text(encoding="utf-8")), args.question
            )
            return _emit({"ok": True, "investigation_plan": plan})
        if args.command == "cdc-validate":
            raw_events = json.loads(Path(args.events).read_text(encoding="utf-8"))
            if not isinstance(raw_events, list):
                raise CdcError("--events must contain a JSON array.")
            result = validate_cdc_batch(raw_events, args.checkpoint_lsn)
            return _emit({"ok": True, "cdc": result})
        if args.command == "reproduce-report":
            report = json.loads(Path(args.report).read_text(encoding="utf-8"))
            verdict = reproduce_report(
                report,
                _manifest(args.old_manifest, args.old_dataset, "old"),
                _manifest(args.new_manifest, args.new_dataset, "new"),
                _read_sql(args.old_sql, args.old_sql_file, "old"),
                _read_sql(args.new_sql, args.new_sql_file, "new"),
                limits=_limits(args),
                parameters=_parameters(args.parameters),
            )
            reproduced = verdict["reexecution"]["status"] == "REPRODUCED"
            return _emit({"ok": reproduced, "reproduction": verdict}, EXIT_OK if reproduced else EXIT_EXECUTION)
        if args.command == "demo":
            with ExitStack() as stack:
                root = files("metrictrace_sdk.examples")
                old_data = stack.enter_context(as_file(root / "local-old.csv"))
                new_data = stack.enter_context(as_file(root / "local-new.csv"))
                report = _local_replay(
                    args,
                    str(old_data),
                    str(new_data),
                    (root / "old.sql").read_text(),
                    (root / "new.sql").read_text(),
                )
        elif args.command == "local-replay":
            report = _local_replay(args)
        else:
            from metrictrace_sdk.client import MetricTraceClient
            from metrictrace_sdk.models import CdcIngestRequest, FourWayReplayRequest, IncidentTransitionRequest

            client = MetricTraceClient(args.api_url, args.token)
            if args.command == "replay-status":
                return _emit({"ok": True, "replay": client.get_replay(args.replay_id)})
            if args.command == "receipt-investigation":
                return _emit(
                    {
                        "ok": True,
                        "investigation": client.get_decision_receipt_investigation(
                            args.receipt_id
                        ),
                    }
                )
            if args.command == "receipt-investigation-plan":
                return _emit(
                    {
                        "ok": True,
                        "investigation_plan": client.plan_decision_receipt_investigation(
                            args.receipt_id, args.question
                        ),
                    }
                )
            if args.command == "remote-cdc-ingest":
                raw_events = json.loads(Path(args.events).read_text(encoding="utf-8"))
                if not isinstance(raw_events, list):
                    raise CdcError("--events must contain a JSON array.")
                result = client.ingest_cdc_events(
                    args.source_id, CdcIngestRequest(args.workspace_id, raw_events)
                )
                return _emit({"ok": True, "cdc": result})
            if args.command == "remote-cdc-status":
                return _emit(
                    {"ok": True, "cdc": client.get_cdc_checkpoint(args.workspace_id, args.source_id)}
                )
            if args.command == "incidents-list":
                return _emit({"ok": True, "incidents": client.list_incidents(args.workspace_id)})
            if args.command == "incident-notification-targets-list":
                return _emit(
                    {"ok": True, "targets": client.list_incident_notification_targets(args.workspace_id)}
                )
            if args.command == "incident-notification-enable":
                return _emit(
                    {
                        "ok": True,
                        "target": client.create_incident_notification_target(
                            args.workspace_id, args.channel
                        ),
                    }
                )
            if args.command == "incident-notification-disable":
                return _emit(
                    {
                        "ok": True,
                        "target": client.deactivate_incident_notification_target(
                            args.workspace_id, args.target_id
                        ),
                    }
                )
            if args.command == "audit-events-list":
                return _emit(
                    {"ok": True, "events": client.list_workspace_audit_events(args.workspace_id, args.limit)}
                )
            if args.command == "observations-list":
                return _emit(
                    {
                        "ok": True,
                        "observations": client.list_metric_observations(
                            args.workspace_id, args.definition_id, args.limit
                        ),
                    }
                )
            if args.command == "observation-schedules-list":
                return _emit(
                    {"ok": True, "schedules": client.list_metric_observation_schedules(args.workspace_id)}
                )
            if args.command == "observation-schedule-create":
                return _emit(
                    {
                        "ok": True,
                        "schedule": client.create_metric_observation_schedule(
                            args.workspace_id,
                            args.definition_id,
                            args.source_id,
                            args.interval_seconds,
                        ),
                    }
                )
            if args.command == "observation-schedule-deactivate":
                return _emit(
                    {
                        "ok": True,
                        "schedule": client.deactivate_metric_observation_schedule(
                            args.workspace_id, args.schedule_id
                        ),
                    }
                )
            if args.command == "system-health":
                return _emit({"ok": True, "system_health": client.get_queue_health(args.workspace_id)})
            if args.command == "incident-inspect":
                return _emit({"ok": True, "incident": client.get_incident(args.incident_id)})
            if args.command == "source-versions":
                return _emit(
                    {
                        "ok": True,
                        "dataset_versions": client.list_source_versions(
                            args.workspace_id,
                            args.source_id,
                            args.known_at,
                            args.source_observed_at,
                        ),
                    }
                )
            if args.command == "incident-transition":
                result = client.transition_incident(
                    args.incident_id, IncidentTransitionRequest(args.status)
                )
                return _emit({"ok": True, "incident": result})
            if args.command == "remote-lineage-inspect":
                from metrictrace_sdk.models import StaticLineageRequest

                result = client.inspect_static_lineage(
                    StaticLineageRequest(
                        args.workspace_id,
                        _read_sql(args.sql, args.sql_file, "metric"),
                        [table.strip() for table in args.tables.split(",") if table.strip()],
                    )
                )
                return _emit({"ok": True, "lineage": result.lineage})
            if args.command == "remote-lineage-list":
                return _emit(
                    {
                        "ok": True,
                        "snapshots": client.list_lineage_snapshots(
                            args.workspace_id, args.definition_id, args.dataset_version_id
                        ),
                    }
                )
            if args.command == "remote-lineage-graph":
                return _emit(
                    {
                        "ok": True,
                        "lineage": client.get_lineage_graph(
                            args.workspace_id,
                            definition_id=args.definition_id,
                            dataset_version_id=args.dataset_version_id,
                        ),
                    }
                )
            result = client.run_four_way_replay(
                FourWayReplayRequest(
                    args.workspace_id,
                    args.old_version_id,
                    args.new_version_id,
                    args.old_definition_id,
                    args.new_definition_id,
                )
            )
            return _emit(
                {
                    "ok": True,
                    "replay_id": result.replay_id,
                    "status": result.status,
                    "attribution": result.attribution,
                }
            )
        rendered = (
            markdown_report(report)
            if args.format == "markdown"
            else json.dumps(report, sort_keys=True, indent=2)
        )
        _write_output(rendered, args.output)
        summary = f"Replay complete: total change {report['replay']['attribution']['total_change']}; reconciles={report['replay']['attribution']['reconciles']}"
        return _emit(
            {"ok": True, "output": args.output, "summary": summary}
            if args.output
            else {"ok": True, "report": report, "summary": summary},
            human=args.human,
        )
    except InvalidOperation:
        return _emit(
            {
                "ok": False,
                "error": {
                    "code": "invalid_decimal",
                    "message": "Metric values must be finite decimal values.",
                },
            },
            EXIT_USAGE,
        )
    except (ValueError, LocalReplayError, DatasetDiffError, ContractError, RegressionError, JoinAuditError, LineageError, CdcError) as exc:
        message = str(exc)
        code = EXIT_RESOURCE if "limit" in message or "terminated" in message else EXIT_POLICY
        return _emit(
            {"ok": False, "error": {"code": "local_replay_error", "message": message}}, code
        )
    except RemoteMetricTraceError as exc:
        return _emit(
            {
                "ok": False,
                "error": {"code": exc.code, "message": str(exc), "status_code": exc.status_code},
            },
            EXIT_REMOTE,
        )
    except Exception as exc:
        return _emit(
            {"ok": False, "error": {"code": "execution_error", "message": str(exc)[:512]}},
            EXIT_EXECUTION,
        )


if __name__ == "__main__":
    raise SystemExit(main())

