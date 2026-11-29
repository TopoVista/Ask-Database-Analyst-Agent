"use client";

import { AlertTriangle, CheckCircle2, Info, Code2, Table2, BarChart3 } from "lucide-react";
import type { QueryResult } from "@/types/agent";
import { DataTable } from "./DataTable";
import { ChartRenderer } from "./ChartRenderer";
import { InsightCard } from "./InsightCard";
import { DashboardView } from "./DashboardView";
import type { DashboardResult } from "@/types/agent";
import { cn } from "@/lib/utils";

/* ─── Status badge ─────────────────────────────────────────────── */
function StatusRow({ result, fallbackLabel }: { result: QueryResult; fallbackLabel: string }) {
  if (!result.success) {
    return (
      <div className="flex items-start gap-2.5 rounded-xl border border-danger/20 bg-danger/8 px-4 py-3">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
        <div>
          <p className="text-sm font-medium text-danger/90">Query step failed</p>
          <p className="mt-0.5 text-xs leading-5 text-danger/70">{sanitizeError(result.error)}</p>
        </div>
      </div>
    );
  }
  if (!result.rows.length) {
    return (
      <div className="flex items-center gap-2.5 rounded-xl border border-white/8 bg-white/[0.03] px-4 py-3">
        <Info className="h-4 w-4 shrink-0 text-muted-fg" />
        <span className="text-sm text-muted-fg">No rows returned — query ran successfully.</span>
      </div>
    );
  }
  return (
    <div className="flex items-center gap-2.5 rounded-xl border border-success/20 bg-success/8 px-4 py-3">
      <CheckCircle2 className="h-4 w-4 shrink-0 text-success" />
      <span className="text-sm text-success/90">{fallbackLabel}</span>
    </div>
  );
}

/* ─── SQL block ────────────────────────────────────────────────── */
function SqlBlock({ sql }: { sql: string }) {
  return (
    <div className="rounded-2xl border border-white/8 bg-[rgba(8,12,24,0.95)]">
      <div className="flex items-center gap-2 border-b border-white/6 px-4 py-2.5">
        <Code2 className="h-3.5 w-3.5 text-blue/60" />
        <span className="text-[10px] uppercase tracking-[0.24em] text-muted-fg/70">SQL used</span>
      </div>
      <pre className="overflow-x-auto px-4 py-3 font-mono text-[11.5px] leading-6 text-fg/85 [scrollbar-width:thin]">
        {sql}
      </pre>
    </div>
  );
}

/* ─── Section header ───────────────────────────────────────────── */
function SectionHeader({ title, description, badge }: { title: string; description: string; badge?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/8 px-6 py-5">
      <div>
        <div className="flex items-center gap-2">
          <h3 className="text-base font-semibold text-fg">{title}</h3>
          {badge}
        </div>
        <p className="mt-1 text-sm text-muted-fg">{description}</p>
      </div>
    </div>
  );
}

/* ─── Main ─────────────────────────────────────────────────────── */
export function ResultsPanel({
  results,
  dashboard,
}: {
  results: QueryResult[];
  dashboard?: DashboardResult | null;
}) {
  if (!results.length) return null;

  const first =
    results.find((r) => r.success && r.rows.length > 0) ?? results[0];
  const rowCount = first.rowCount ?? first.rows.length;
  const rowLabel = `${rowCount} ${rowCount === 1 ? "row" : "rows"} returned`;

  return (
    <div className="max-w-4xl space-y-4">

      {/* Primary result */}
      <div className="overflow-hidden rounded-2xl border border-white/8 bg-[rgba(14,19,36,0.92)] shadow-card backdrop-blur-xl">
        <SectionHeader
          title="Query results"
          description="Primary result — the data, SQL, and execution status."
          badge={
            <span className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[10px] font-medium uppercase tracking-[0.18em]",
              first.success
                ? "border-success/25 bg-success/10 text-success"
                : "border-danger/25 bg-danger/10 text-danger"
            )}>
              <span className={cn("h-1.5 w-1.5 rounded-full", first.success ? "bg-success" : "bg-danger")} />
              {first.success ? "OK" : "Error"}
            </span>
          }
        />

        <div className="p-5 space-y-4">
          {/* Chart + SQL side by side on large screens */}
          <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
            <ChartRenderer rows={first.rows} chartSpec={first.chartSpec} />
            <div className="flex flex-col gap-3">
              <SqlBlock sql={first.sql} />
              <StatusRow result={first} fallbackLabel={rowLabel} />
            </div>
          </div>

          {/* Table */}
          {first.rows.length > 0 && (
            <div>
              <div className="mb-2 flex items-center gap-2">
                <Table2 className="h-3.5 w-3.5 text-muted-fg/60" />
                <span className="text-[10px] uppercase tracking-[0.22em] text-muted-fg/60">Result table</span>
              </div>
              <DataTable rows={first.rows} columns={first.columns} />
            </div>
          )}
        </div>
      </div>

      {/* Secondary results */}
      {results.slice(1).map((result) => {
        const rc = result.rowCount ?? result.rows.length;
        const rl = `${rc} ${rc === 1 ? "row" : "rows"} returned`;
        return (
          <div key={result.taskId} className="overflow-hidden rounded-2xl border border-white/8 bg-[rgba(14,19,36,0.92)] shadow-card backdrop-blur-xl">
            <div className="border-b border-white/8 px-6 py-4">
              <div className="flex items-center gap-2">
                <BarChart3 className="h-4 w-4 text-muted-fg/60" />
                <h3 className="text-sm font-semibold text-fg">{result.taskDescription}</h3>
              </div>
            </div>
            <div className="space-y-3 p-5">
              <SqlBlock sql={result.sql} />
              <StatusRow result={result} fallbackLabel={rl} />
              {result.rows.length > 0 && (
                <DataTable rows={result.rows} columns={result.columns} />
              )}
            </div>
          </div>
        );
      })}

      <InsightCard
        title="What this means"
        summary="The SQL and tables above let you inspect the exact evidence behind the agent's answer."
      />
      {dashboard ? <DashboardView dashboard={dashboard} /> : null}
    </div>
  );
}

function sanitizeError(error: string | null | undefined) {
  if (!error) return "The database query did not complete successfully.";
  const compact = error.replace(/\s+/g, " ").trim();
  const low = compact.toLowerCase();
  if (low.includes("does not exist"))  return "The generated SQL referenced a table or column that does not exist in this schema.";
  if (low.includes("syntax error"))    return "The generated SQL had a syntax problem and could not be executed.";
  if (low.includes("permission denied")) return "The connected user does not have permission to run this query.";
  return compact.length > 220 ? `${compact.slice(0, 217)}…` : compact;
}
