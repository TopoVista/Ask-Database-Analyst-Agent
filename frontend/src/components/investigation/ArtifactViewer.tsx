"use client";
import { cn } from "@/lib/utils";
import { TrendingUp, TrendingDown, AlertTriangle, CheckCircle2, XCircle } from "lucide-react";

// ─── Artifact types ────────────────────────────────────────────────

export interface ReplayMatrixArtifact {
  kind: "replay_matrix";
  cells: {
    A: { label: string; value: string | number; description: string };
    B: { label: string; value: string | number; description: string };
    C: { label: string; value: string | number; description: string };
    D: { label: string; value: string | number; description: string };
  };
  attribution?: string;
  total_variance?: string | number;
}

export interface DatasetDiffArtifact {
  kind: "dataset_diff";
  schema_changes?: Array<{ field: string; change: string }>;
  summary: { added: number; removed: number; changed: number; unchanged: number };
  sample_changes?: Array<Record<string, unknown>>;
}

export interface SqlRegressionArtifact {
  kind: "sql_regression";
  baseline_value: number | string;
  candidate_value: number | string;
  diff_pct: number;
  threshold_pct: number;
  gate: "PASS" | "FAIL";
}

export interface ReconciliationArtifact {
  kind: "reconciliation";
  coverage_pct: number;
  clean_match_pct: number;
  missing_count: number;
  duplicate_count: number;
  mismatch_count: number;
  total_rows?: number;
}

export interface JoinAuditArtifact {
  kind: "join_audit";
  joins: Array<{
    left_table: string;
    right_table: string;
    cardinality: string;
    amplification_risk: "none" | "low" | "medium" | "high";
    unmatched_pct?: number;
  }>;
}

export interface ContractsArtifact {
  kind: "contracts";
  results: Array<{
    name: string;
    status: "PASS" | "FAIL" | "ERROR";
    message?: string;
  }>;
}

export interface TimeseriesArtifact {
  kind: "timeseries";
  metric: string;
  anomaly: boolean;
  z_score?: number;
  slope?: number;
  points?: number[];
}

export type ArtifactData =
  | ReplayMatrixArtifact
  | DatasetDiffArtifact
  | SqlRegressionArtifact
  | ReconciliationArtifact
  | JoinAuditArtifact
  | ContractsArtifact
  | TimeseriesArtifact;

// ─── Sub-renderers ────────────────────────────────────────────────

function ReplayMatrix({ data }: { data: ReplayMatrixArtifact }) {
  const cells = [
    { key: "A", ...data.cells.A },
    { key: "B", ...data.cells.B },
    { key: "C", ...data.cells.C },
    { key: "D", ...data.cells.D },
  ];
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-2">
        {cells.map((cell) => (
          <div key={cell.key} className="rounded-[6px] border border-border bg-panel-secondary p-3">
            <p className="text-[11px] font-semibold text-muted-fg">{cell.label}</p>
            <p className="mt-1 text-[22px] font-semibold tabular-nums text-fg">{cell.value}</p>
            <p className="mt-0.5 text-[11.5px] text-fg-secondary">{cell.description}</p>
          </div>
        ))}
      </div>
      {data.attribution && (
        <div className="rounded-[4px] border border-accent/20 bg-accent/5 px-3 py-2 text-[12.5px] text-fg">
          <span className="font-medium text-accent">Attribution: </span>{data.attribution}
        </div>
      )}
    </div>
  );
}

function DatasetDiff({ data }: { data: DatasetDiffArtifact }) {
  const { summary } = data;
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-4 gap-2">
        {[
          { label: "Added", value: summary.added, color: "text-success" },
          { label: "Removed", value: summary.removed, color: "text-danger" },
          { label: "Changed", value: summary.changed, color: "text-warning" },
          { label: "Unchanged", value: summary.unchanged, color: "text-muted-fg" },
        ].map((item) => (
          <div key={item.label} className="rounded-[6px] border border-border bg-panel-secondary p-2.5 text-center">
            <p className={cn("text-[18px] font-semibold tabular-nums", item.color)}>{item.value.toLocaleString()}</p>
            <p className="text-[11px] text-muted-fg">{item.label}</p>
          </div>
        ))}
      </div>
      {data.schema_changes && data.schema_changes.length > 0 && (
        <div className="rounded-[6px] border border-border bg-panel overflow-hidden">
          <p className="border-b border-border px-3 py-1.5 text-[11px] font-semibold uppercase tracking-widest text-muted-fg">Schema Changes</p>
          {data.schema_changes.map((sc, i) => (
            <div key={i} className="flex items-center gap-2 border-b border-border px-3 py-1.5 last:border-0 text-[12px]">
              <span className="font-mono text-fg">{sc.field}</span>
              <span className="text-muted-fg">→</span>
              <span className="text-warning">{sc.change}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function SqlRegression({ data }: { data: SqlRegressionArtifact }) {
  const passed = data.gate === "PASS";
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        {passed
          ? <CheckCircle2 className="h-5 w-5 text-success" strokeWidth={1.5} />
          : <XCircle className="h-5 w-5 text-danger" strokeWidth={1.5} />}
        <span className={cn("text-[15px] font-semibold", passed ? "text-success" : "text-danger")}>
          Gate {data.gate}
        </span>
        <span className="text-[12px] text-muted-fg ml-auto">
          Threshold ±{data.threshold_pct}%
        </span>
      </div>
      <div className="grid grid-cols-3 gap-2">
        <div className="rounded-[6px] border border-border bg-panel-secondary p-3">
          <p className="text-[11px] text-muted-fg">Baseline</p>
          <p className="mt-1 font-mono text-[16px] font-semibold text-fg">{data.baseline_value}</p>
        </div>
        <div className="rounded-[6px] border border-border bg-panel-secondary p-3">
          <p className="text-[11px] text-muted-fg">Candidate</p>
          <p className="mt-1 font-mono text-[16px] font-semibold text-fg">{data.candidate_value}</p>
        </div>
        <div className={cn("rounded-[6px] border p-3", passed ? "border-success/30 bg-success/5" : "border-danger/30 bg-danger/5")}>
          <p className="text-[11px] text-muted-fg">Difference</p>
          <p className={cn("mt-1 font-mono text-[16px] font-semibold", passed ? "text-success" : "text-danger")}>
            {data.diff_pct > 0 ? "+" : ""}{data.diff_pct.toFixed(2)}%
          </p>
        </div>
      </div>
    </div>
  );
}

function Reconciliation({ data }: { data: ReconciliationArtifact }) {
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
      {[
        { label: "Coverage", value: `${data.coverage_pct.toFixed(1)}%`, color: data.coverage_pct > 90 ? "text-success" : "text-warning" },
        { label: "Clean Match", value: `${data.clean_match_pct.toFixed(1)}%`, color: data.clean_match_pct > 95 ? "text-success" : "text-warning" },
        { label: "Missing", value: data.missing_count.toLocaleString(), color: data.missing_count === 0 ? "text-success" : "text-danger" },
        { label: "Duplicates", value: data.duplicate_count.toLocaleString(), color: data.duplicate_count === 0 ? "text-success" : "text-warning" },
        { label: "Mismatches", value: data.mismatch_count.toLocaleString(), color: data.mismatch_count === 0 ? "text-success" : "text-danger" },
        ...(data.total_rows !== undefined ? [{ label: "Total Rows", value: data.total_rows.toLocaleString(), color: "text-fg" as const }] : []),
      ].map((item) => (
        <div key={item.label} className="rounded-[6px] border border-border bg-panel-secondary p-3">
          <p className="text-[11px] text-muted-fg">{item.label}</p>
          <p className={cn("mt-1 text-[18px] font-semibold tabular-nums", item.color)}>{item.value}</p>
        </div>
      ))}
    </div>
  );
}

function JoinAudit({ data }: { data: JoinAuditArtifact }) {
  const riskColor = { none: "text-success", low: "text-success", medium: "text-warning", high: "text-danger" };
  return (
    <div className="rounded-[6px] border border-border bg-panel overflow-hidden">
      <div className="border-b border-border px-3 py-1.5 grid grid-cols-4 gap-2 text-[11px] font-semibold uppercase tracking-widest text-muted-fg">
        <span>Left</span><span>Right</span><span>Cardinality</span><span>Risk</span>
      </div>
      {data.joins.map((j, i) => (
        <div key={i} className="border-b border-border px-3 py-2 grid grid-cols-4 gap-2 text-[12.5px] last:border-0">
          <span className="font-mono text-fg truncate">{j.left_table}</span>
          <span className="font-mono text-fg truncate">{j.right_table}</span>
          <span className="text-fg-secondary">{j.cardinality}</span>
          <span className={cn("font-medium", riskColor[j.amplification_risk])}>{j.amplification_risk}</span>
        </div>
      ))}
    </div>
  );
}

function Contracts({ data }: { data: ContractsArtifact }) {
  return (
    <div className="rounded-[6px] border border-border bg-panel overflow-hidden">
      <div className="border-b border-border px-3 py-1.5 grid grid-cols-3 gap-2 text-[11px] font-semibold uppercase tracking-widest text-muted-fg">
        <span className="col-span-2">Contract</span><span>Status</span>
      </div>
      {data.results.map((r, i) => (
        <div key={i} className="border-b border-border px-3 py-2 grid grid-cols-3 gap-2 text-[12.5px] last:border-0">
          <span className="col-span-2 text-fg">{r.name}</span>
          <span className={cn("font-semibold", r.status === "PASS" ? "text-success" : r.status === "FAIL" ? "text-danger" : "text-warning")}>
            {r.status}
          </span>
        </div>
      ))}
    </div>
  );
}

function Timeseries({ data }: { data: TimeseriesArtifact }) {
  const hasPoints = data.points && data.points.length > 0;
  const max = hasPoints ? Math.max(...data.points!) : 1;
  const min = hasPoints ? Math.min(...data.points!) : 0;
  const range = max - min || 1;

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <span className="text-[13px] font-medium text-fg">{data.metric}</span>
        {data.anomaly && (
          <span className="rounded-[3px] bg-danger/10 px-1.5 py-0.5 text-[11px] font-medium text-danger">Anomaly Detected</span>
        )}
        {data.z_score !== undefined && (
          <span className="ml-auto font-mono text-[12px] text-muted-fg">Z={data.z_score.toFixed(2)}</span>
        )}
      </div>
      {hasPoints && (
        <div className="flex h-16 items-end gap-0.5">
          {data.points!.map((v, i) => {
            const h = ((v - min) / range) * 100;
            return (
              <div
                key={i}
                className={cn("flex-1 rounded-t-[2px] min-h-[2px]", data.anomaly && i === data.points!.length - 1 ? "bg-danger" : "bg-accent/50")}
                style={{ height: `${Math.max(h, 2)}%` }}
              />
            );
          })}
        </div>
      )}
      {data.slope !== undefined && (
        <div className="flex items-center gap-1.5 text-[12px] text-muted-fg">
          {data.slope > 0 ? <TrendingUp className="h-3.5 w-3.5 text-success" /> : <TrendingDown className="h-3.5 w-3.5 text-danger" />}
          Slope: {data.slope > 0 ? "+" : ""}{data.slope.toFixed(4)} per period
        </div>
      )}
    </div>
  );
}

// ─── Main router ─────────────────────────────────────────────────

const ARTIFACT_LABELS: Partial<Record<ArtifactData["kind"], string>> = {
  replay_matrix: "Four-Way Historical Replay",
  dataset_diff: "Dataset Diff",
  sql_regression: "SQL Regression Gate",
  reconciliation: "Settlement Reconciliation",
  join_audit: "Join Audit",
  contracts: "Metric Contracts",
  timeseries: "Time-Series Analysis",
};

interface ArtifactViewerProps {
  artifact: ArtifactData;
  index?: number;
}

export function ArtifactViewer({ artifact, index }: ArtifactViewerProps) {
  const label = ARTIFACT_LABELS[artifact.kind] ?? artifact.kind;
  return (
    <div className="rounded-[6px] border border-border bg-panel">
      <div className="flex items-center gap-2 border-b border-border px-4 py-2.5">
        {index !== undefined && (
          <span className="flex h-5 w-5 items-center justify-center rounded-full bg-panel-secondary text-[10px] font-semibold text-muted-fg">{index + 1}</span>
        )}
        <h4 className="text-[12px] font-semibold text-fg-secondary uppercase tracking-widest">{label}</h4>
      </div>
      <div className="p-4">
        {artifact.kind === "replay_matrix" && <ReplayMatrix data={artifact} />}
        {artifact.kind === "dataset_diff" && <DatasetDiff data={artifact} />}
        {artifact.kind === "sql_regression" && <SqlRegression data={artifact} />}
        {artifact.kind === "reconciliation" && <Reconciliation data={artifact} />}
        {artifact.kind === "join_audit" && <JoinAudit data={artifact} />}
        {artifact.kind === "contracts" && <Contracts data={artifact} />}
        {artifact.kind === "timeseries" && <Timeseries data={artifact} />}
      </div>
    </div>
  );
}
